"""Generate loan contracts linked to the synthetic customer population."""

import math
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
import pandas as pd

from bank_risk_data.config import GenerationConfig, LoanProductSettings
from bank_risk_data.generators.common import (
    add_months_clamped,
    allocate_counts,
    choose_weighted_indices,
    sample_categories,
    uniform_date,
)

LOAN_CONTRACT_COLUMNS = [
    "loan_id",
    "customer_id",
    "loan_product_type",
    "loan_amount",
    "annual_interest_rate",
    "loan_term_months",
    "origination_date",
    "maturity_date",
    "monthly_installment",
    "loan_purpose",
    "created_at",
]


def _customer_selection_weights(
    incomes: np.ndarray, config: GenerationConfig
) -> np.ndarray:
    settings = config.loan_generation
    weights = np.sqrt(
        (incomes + settings.customer_selection_income_offset)
        / settings.customer_selection_income_reference
    )
    return np.clip(
        weights,
        settings.customer_selection_weight_min,
        settings.customer_selection_weight_max,
    )


def _amount_income_factors(incomes: np.ndarray, config: GenerationConfig) -> np.ndarray:
    settings = config.loan_generation
    factors = np.sqrt(incomes / settings.amount_income_reference)
    return np.clip(
        factors, settings.amount_income_weight_min, settings.amount_income_weight_max
    )


def _customer_indices_for_loans(
    customers: pd.DataFrame, config: GenerationConfig, rng: np.random.Generator
) -> list[int]:
    settings = config.loan_generation
    customer_count = len(customers)
    incomes = customers["annual_income"].to_numpy(dtype=float)
    selection_weights = _customer_selection_weights(incomes, config)
    profile_shares = {
        item.loan_count: item.share
        for item in settings.customer_loan_count_distribution
    }
    profile_counts = allocate_counts(customer_count, profile_shares)

    available = list(range(customer_count))
    assigned: list[int] = []
    for loan_count in sorted(profile_counts, reverse=True):
        profile_size = profile_counts[loan_count]
        if loan_count == 0:
            continue
        chosen = choose_weighted_indices(
            available,
            selection_weights[available],
            profile_size,
            rng,
        )
        chosen_set = set(chosen)
        available = [index for index in available if index not in chosen_set]
        for customer_index in chosen:
            assigned.extend([customer_index] * loan_count)

    if len(assigned) != config.record_targets.loans:
        raise ValueError(
            "customer loan-count assumptions do not produce the configured loan target"
        )
    return assigned


def _assign_products(
    customer_indices: list[int],
    customers: pd.DataFrame,
    config: GenerationConfig,
    rng: np.random.Generator,
) -> list[LoanProductSettings]:
    incomes = customers["annual_income"].to_numpy(dtype=float)[customer_indices]
    customer_weights = _customer_selection_weights(incomes, config)
    product_shares = {
        product.key: product.share for product in config.loan_generation.products
    }
    product_counts = allocate_counts(len(customer_indices), product_shares)
    product_by_key = {
        product.key: product for product in config.loan_generation.products
    }
    available = list(range(len(customer_indices)))
    assigned: list[LoanProductSettings | None] = [None] * len(customer_indices)

    products_in_order = sorted(
        config.loan_generation.products,
        key=lambda product: (product.share, product.key),
    )
    for product in products_in_order:
        product_weights = (
            customer_weights[available] ** product.income_assignment_exponent
        )
        chosen = choose_weighted_indices(
            available, product_weights, product_counts[product.key], rng
        )
        for index in chosen:
            assigned[index] = product
        chosen_set = set(chosen)
        available = [index for index in available if index not in chosen_set]

    if any(product is None for product in assigned):
        raise RuntimeError("not every loan received a product assignment")
    return [product for product in assigned if product is not None]


def _assign_terms(
    customer_indices: list[int],
    customers: pd.DataFrame,
    config: GenerationConfig,
    rng: np.random.Generator,
) -> list[int]:
    incomes = customers["annual_income"].to_numpy(dtype=float)[customer_indices]
    affordability = _amount_income_factors(incomes, config)
    term_shares = {term.months: term.share for term in config.loan_generation.terms}
    term_counts = allocate_counts(len(customer_indices), term_shares)
    available = list(range(len(customer_indices)))
    assigned: list[int | None] = [None] * len(customer_indices)

    terms_in_order = sorted(
        config.loan_generation.terms,
        key=lambda term: (term.share, term.months),
    )
    for term in terms_in_order:
        exponent = (
            (36 - term.months) / 24
        ) * config.loan_generation.term_income_weighting_power
        term_weights = affordability[available] ** exponent
        chosen = choose_weighted_indices(
            available, term_weights, term_counts[term.months], rng
        )
        for index in chosen:
            assigned[index] = term.months
        chosen_set = set(chosen)
        available = [index for index in available if index not in chosen_set]

    if any(term is None for term in assigned):
        raise RuntimeError("not every loan received a term assignment")
    return [int(term) for term in assigned if term is not None]


def _monthly_installment(
    principal: float, annual_rate_percent: float, term: int
) -> float:
    principal_decimal = Decimal(str(principal))
    monthly_rate = Decimal(str(annual_rate_percent)) / Decimal("1200")
    factor = (Decimal("1") + monthly_rate) ** term
    payment = principal_decimal * monthly_rate * factor / (factor - Decimal("1"))
    return float(payment.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _sample_purpose(
    product: LoanProductSettings,
    count: int,
    rng: np.random.Generator,
) -> list[str]:
    return [
        str(purpose)
        for purpose in sample_categories(count, product.purpose_distribution, rng)
    ]


def generate_loans(
    customers: pd.DataFrame,
    config: GenerationConfig,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Generate loan contract terms for the supplied customer population.

    This stage intentionally returns contract fields only. Status, balances,
    repayments, days past due, and default labels will be derived after the
    repayment and monthly snapshot histories have been generated.
    """
    required_columns = {"customer_id", "annual_income", "customer_since"}
    missing = required_columns - set(customers.columns)
    if missing:
        raise ValueError(f"customers is missing required columns: {sorted(missing)}")
    if len(customers) != config.record_targets.customers:
        raise ValueError(
            f"expected {config.record_targets.customers} customers, received {len(customers)}"
        )
    if (
        customers["customer_id"].isna().any()
        or customers["customer_id"].duplicated().any()
    ):
        raise ValueError("customer_id values must be present and unique")
    if (
        customers["annual_income"].isna().any()
        or (customers["annual_income"] < 0).any()
    ):
        raise ValueError("customer annual_income must be present and non-negative")
    customer_since_values = pd.to_datetime(customers["customer_since"], errors="coerce")
    if customer_since_values.isna().any():
        raise ValueError("customer_since must contain valid dates")
    customer_since_dates = [value.date() for value in customer_since_values]
    if any(value > config.dates.loan_origination_end for value in customer_since_dates):
        raise ValueError("customer_since cannot be after the loan origination period")

    customer_indices = _customer_indices_for_loans(customers, config, rng)
    products = _assign_products(customer_indices, customers, config, rng)
    terms = _assign_terms(customer_indices, customers, config, rng)
    incomes = customers["annual_income"].to_numpy(dtype=float)[customer_indices]
    amount_factors = _amount_income_factors(incomes, config)

    rows: list[dict[str, object] | None] = [None] * len(customer_indices)
    for product in config.loan_generation.products:
        indices = [
            index
            for index, assigned_product in enumerate(products)
            if assigned_product.key == product.key
        ]
        if not indices:
            continue
        base_amounts = rng.lognormal(
            mean=math.log(product.amount_median),
            sigma=config.loan_generation.amount_lognormal_sigma,
            size=len(indices),
        )
        amounts = np.clip(
            base_amounts * amount_factors[indices],
            product.amount_min,
            product.amount_max,
        )
        aprs = np.round(
            rng.uniform(product.apr_min, product.apr_max, size=len(indices)), 2
        )
        purposes = _sample_purpose(product, len(indices), rng)

        for local_index, row_index in enumerate(indices):
            customer_index = customer_indices[row_index]
            customer = customers.iloc[customer_index]
            origination_start = max(
                config.dates.loan_origination_start,
                customer_since_dates[customer_index],
            )
            origination_date = uniform_date(
                origination_start, config.dates.loan_origination_end, rng
            )
            term = terms[row_index]
            amount = round(float(amounts[local_index]), 2)
            apr = float(aprs[local_index])
            rows[row_index] = {
                "customer_id": customer["customer_id"],
                "loan_product_type": product.label,
                "loan_amount": amount,
                "annual_interest_rate": apr,
                "loan_term_months": term,
                "origination_date": origination_date,
                "maturity_date": add_months_clamped(origination_date, term),
                "monthly_installment": _monthly_installment(amount, apr, term),
                "loan_purpose": purposes[local_index],
                "created_at": datetime.combine(origination_date, time(hour=12)),
            }

    if any(row is None for row in rows):
        raise RuntimeError("not every loan contract was populated")

    permutation = rng.permutation(len(rows))
    shuffled_rows = [rows[int(index)] for index in permutation]
    finalized_rows = []
    for index, row in enumerate(shuffled_rows, start=1):
        if row is None:
            raise RuntimeError("not every loan contract was populated")
        finalized_rows.append({"loan_id": f"LOAN{index:06d}", **row})

    result = pd.DataFrame(finalized_rows, columns=LOAN_CONTRACT_COLUMNS)
    if len(result) != config.record_targets.loans:
        raise RuntimeError(
            "generated loan row count does not match the configured target"
        )
    return result
