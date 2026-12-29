"""Simulate scheduled loan instalments and the payments applied to them."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

import numpy as np
import pandas as pd

from bank_risk_data.config import GenerationConfig
from bank_risk_data.generators.common import add_months_clamped, sample_categories

REPAYMENT_COLUMNS = [
    "repayment_id",
    "loan_id",
    "scheduled_due_date",
    "actual_payment_date",
    "scheduled_amount",
    "amount_paid",
    "repayment_status",
    "days_late",
    "payment_method",
    "created_at",
]

# These frames are intermediate working data. Only `repayments` is a core CSV.
INSTALLMENT_COLUMNS = [
    "repayment_id",
    "loan_id",
    "scheduled_due_date",
    "scheduled_amount",
    "payment_method",
]
PAYMENT_EVENT_COLUMNS = [
    "loan_id",
    "payment_date",
    "amount",
    "principal_applied",
    "interest_applied",
]
ALLOCATION_COLUMNS = [
    "repayment_id",
    "payment_date",
    "amount_applied",
    "principal_applied",
    "interest_applied",
]


@dataclass(frozen=True)
class RepaymentSimulation:
    """Core repayment rows plus in-memory detail needed for month-end snapshots."""

    repayments: pd.DataFrame
    installments: pd.DataFrame
    payment_events: pd.DataFrame
    allocations: pd.DataFrame


def _as_date(value: object, field: str) -> date:
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        raise ValueError(f"{field} must contain valid dates")
    return parsed.date()


def _validate_inputs(
    loans: pd.DataFrame, customers: pd.DataFrame, config: GenerationConfig
) -> dict[str, float]:
    loan_columns = {
        "loan_id",
        "customer_id",
        "loan_amount",
        "annual_interest_rate",
        "loan_term_months",
        "origination_date",
        "monthly_installment",
    }
    customer_columns = {"customer_id", "annual_income"}
    missing_loans = loan_columns - set(loans.columns)
    missing_customers = customer_columns - set(customers.columns)
    if missing_loans:
        raise ValueError(f"loans is missing required columns: {sorted(missing_loans)}")
    if missing_customers:
        raise ValueError(
            f"customers is missing required columns: {sorted(missing_customers)}"
        )
    if len(loans) != config.record_targets.loans:
        raise ValueError(
            f"expected {config.record_targets.loans} loans, received {len(loans)}"
        )
    if len(customers) != config.record_targets.customers:
        raise ValueError(
            f"expected {config.record_targets.customers} customers, received {len(customers)}"
        )
    if loans["loan_id"].isna().any() or loans["loan_id"].duplicated().any():
        raise ValueError("loan_id values must be present and unique")
    if customers["customer_id"].isna().any() or customers["customer_id"].duplicated().any():
        raise ValueError("customer_id values must be present and unique")
    if customers["annual_income"].isna().any() or (customers["annual_income"] < 0).any():
        raise ValueError("customer annual_income must be present and non-negative")
    customer_ids = set(customers["customer_id"])
    if not set(loans["customer_id"]).issubset(customer_ids):
        raise ValueError("every loan customer_id must refer to a supplied customer")
    if (loans["loan_amount"] <= 0).any() or (loans["monthly_installment"] <= 0).any():
        raise ValueError("loan amounts and monthly installments must be positive")
    if (loans["loan_term_months"] <= 0).any():
        raise ValueError("loan terms must be positive")

    incomes = customers.set_index("customer_id")["annual_income"].astype(float)
    return incomes.to_dict()


def _money(value: float) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _adjusted_outcomes(
    profile: str, payment_burden: float, config: GenerationConfig
) -> tuple[list[str], np.ndarray]:
    base = config.repayment_generation.outcome_probabilities[profile]
    multiplier = min(
        1.0 + payment_burden,
        config.repayment_generation.payment_burden_multiplier_max,
    )
    # Higher burden shifts probability away from on-time payment and toward each
    # of the three difficulty outcomes, then normalises the weights to one.
    weights = {
        "On time": base["On time"] / multiplier,
        "Late": base["Late"] * multiplier,
        "Partial": base["Partial"] * multiplier,
        "Missed": base["Missed"] * multiplier,
    }
    labels = list(weights)
    probabilities = np.asarray(list(weights.values()), dtype=float)
    probabilities /= probabilities.sum()
    return labels, probabilities


def _scheduled_due_amounts(
    principal: float, annual_rate_percent: float, monthly_payment: float, term: int
) -> list[float]:
    """Build a rounded amortisation schedule, adjusting the final due for cents."""
    balance = Decimal(str(principal))
    rate = Decimal(str(annual_rate_percent)) / Decimal("1200")
    regular = Decimal(str(monthly_payment))
    amounts: list[float] = []
    for month in range(1, term + 1):
        interest = (balance * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        due = balance + interest if month == term else regular
        principal_paid = min(balance, max(Decimal("0"), due - interest))
        balance -= principal_paid
        amounts.append(float(due.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)))
    return amounts


def simulate_repayment_history(
    loans: pd.DataFrame,
    customers: pd.DataFrame,
    config: GenerationConfig,
    rng: np.random.Generator,
) -> RepaymentSimulation:
    """Generate repayment records through the reporting end date.

    One core row represents one contractual instalment due by the reporting
    cutoff. A payment may be applied to an older unpaid instalment. Payment
    events and allocations are returned in memory for snapshot reconciliation;
    they are not additional core datasets.
    """
    customer_income = _validate_inputs(loans, customers, config)
    settings = config.repayment_generation
    profiles = sample_categories(len(loans), settings.profile_distribution, rng)
    income_addon = settings.payment_burden_income_addon
    max_delay = settings.maximum_payment_delay_days
    partial_min = settings.partial_payment_min_fraction
    partial_max = settings.partial_payment_max_fraction
    payment_methods = list(settings.payment_method_distribution)
    payment_method_weights = np.asarray(
        list(settings.payment_method_distribution.values()), dtype=float
    )

    repayment_rows: list[dict[str, object]] = []
    installment_rows: list[dict[str, object]] = []
    payment_event_rows: list[dict[str, object]] = []
    allocation_rows: list[dict[str, object]] = []
    repayment_counter = 0
    cutoff = config.dates.reporting_end

    for loan, profile in zip(loans.itertuples(index=False), profiles):
        origination = _as_date(loan.origination_date, "origination_date")
        if not config.dates.loan_origination_start <= origination <= cutoff:
            raise ValueError(f"loan {loan.loan_id} has an origination date outside the configured period")
        due_amounts = _scheduled_due_amounts(
            float(loan.loan_amount),
            float(loan.annual_interest_rate),
            float(loan.monthly_installment),
            int(loan.loan_term_months),
        )
        income = customer_income[loan.customer_id]
        burden = float(loan.monthly_installment) / (income / 12.0 + income_addon)
        outcome_labels, outcome_weights = _adjusted_outcomes(profile, burden, config)

        obligations: list[dict[str, object]] = []
        pending_events: list[dict[str, object]] = []
        scheduled_due_dates = [
            add_months_clamped(origination, month)
            for month in range(1, int(loan.loan_term_months) + 1)
        ]

        def apply_event(event: dict[str, object], principal_balance: float) -> float:
            nonlocal allocation_rows, payment_event_rows
            outstanding_due = sum(
                float(obligation["remaining_amount"]) for obligation in obligations
            )
            # Limit a delayed debit to amounts still owed when it arrives. This
            # prevents charging a second payment for an instalment already cleared.
            collected_amount = min(float(event["amount"]), outstanding_due)
            if collected_amount <= 0.01:
                return principal_balance
            remaining_cash = collected_amount
            event_principal = 0.0
            event_interest = 0.0
            for obligation in obligations:
                if remaining_cash <= 0.0001:
                    break
                due_remaining = float(obligation["remaining_amount"])
                if due_remaining <= 0.0001:
                    continue
                # Interest is paid before principal within the oldest outstanding
                # instalment, then any remaining cash moves to the next due.
                interest_remaining = float(obligation["remaining_interest"])
                interest_paid = min(remaining_cash, interest_remaining)
                principal_remaining = float(obligation["remaining_principal"])
                principal_paid = min(
                    remaining_cash - interest_paid, principal_remaining
                )
                amount_applied = interest_paid + principal_paid
                obligation["remaining_interest"] = interest_remaining - interest_paid
                obligation["remaining_principal"] = principal_remaining - principal_paid
                obligation["remaining_amount"] = max(
                    0.0, due_remaining - amount_applied
                )
                obligation["amount_paid"] = float(obligation["amount_paid"]) + amount_applied
                obligation["last_payment_date"] = event["payment_date"]
                remaining_cash -= amount_applied
                event_interest += interest_paid
                event_principal += principal_paid
                if amount_applied > 0:
                    allocation_rows.append(
                        {
                            "repayment_id": obligation["repayment_id"],
                            "payment_date": event["payment_date"],
                            "amount_applied": _money(amount_applied),
                            "principal_applied": _money(principal_paid),
                            "interest_applied": _money(interest_paid),
                        }
                    )
            if remaining_cash > 0.01:
                raise RuntimeError(
                    f"payment allocation for loan {loan.loan_id} left an unexplained amount"
                )
            payment_event_rows.append(
                {
                    "loan_id": loan.loan_id,
                    "payment_date": event["payment_date"],
                    "amount": _money(collected_amount),
                    "principal_applied": _money(event_principal),
                    "interest_applied": _money(event_interest),
                }
            )
            return max(0.0, principal_balance - event_principal)

        principal_balance = float(loan.loan_amount)
        for month_number, due_date in enumerate(scheduled_due_dates, start=1):
            if due_date > cutoff:
                break

            before_due = [event for event in pending_events if event["payment_date"] < due_date]
            pending_events = [event for event in pending_events if event["payment_date"] >= due_date]
            for event in sorted(before_due, key=lambda item: item["payment_date"]):
                principal_balance = apply_event(event, principal_balance)

            if principal_balance <= 0.005 and all(
                float(item["remaining_amount"]) <= 0.005 for item in obligations
            ):
                break

            scheduled_amount = due_amounts[month_number - 1]
            monthly_rate = float(loan.annual_interest_rate) / 1200.0
            interest_due = min(
                scheduled_amount,
                _money(principal_balance * monthly_rate),
            )
            # If earlier payments reduced principal ahead of schedule, the final
            # amount due cannot exceed the remaining principal plus this period's
            # interest. This also adjusts the last scheduled amount for rounding.
            scheduled_amount = min(
                scheduled_amount, _money(principal_balance + interest_due)
            )
            interest_due = min(interest_due, scheduled_amount)
            principal_due = min(
                principal_balance, max(0.0, scheduled_amount - interest_due)
            )
            # Any final-cent difference remains a due amount, but never becomes
            # additional principal or capitalised interest.
            repayment_counter += 1
            repayment_id = f"REP{repayment_counter:06d}"
            payment_method = str(
                rng.choice(payment_methods, p=payment_method_weights)
            )
            obligation = {
                "repayment_id": repayment_id,
                "loan_id": loan.loan_id,
                "scheduled_due_date": due_date,
                "scheduled_amount": scheduled_amount,
                "payment_method": payment_method,
                "remaining_amount": scheduled_amount,
                "remaining_interest": interest_due,
                "remaining_principal": principal_due,
                "amount_paid": 0.0,
                "last_payment_date": None,
            }
            obligations.append(obligation)
            installment_rows.append(
                {
                    "repayment_id": repayment_id,
                    "loan_id": loan.loan_id,
                    "scheduled_due_date": due_date,
                    "scheduled_amount": scheduled_amount,
                    "payment_method": payment_method,
                }
            )

            same_day_prior_events = [
                event for event in pending_events if event["payment_date"] == due_date
            ]
            pending_events = [
                event for event in pending_events if event["payment_date"] != due_date
            ]
            for event in same_day_prior_events:
                principal_balance = apply_event(event, principal_balance)

            outcome = str(rng.choice(outcome_labels, p=outcome_weights))
            if outcome == "Missed":
                continue
            payment_amount = scheduled_amount
            if outcome == "Partial":
                payment_amount = _money(
                    scheduled_amount * float(rng.uniform(partial_min, partial_max))
                )
            delay = (
                int(rng.integers(1, max_delay + 1))
                if outcome in {"Late", "Partial"} and max_delay > 0
                else 0
            )
            payment_date = due_date + timedelta(days=delay)
            if payment_date > cutoff:
                continue
            event = {"payment_date": payment_date, "amount": payment_amount}
            if payment_date == due_date:
                principal_balance = apply_event(event, principal_balance)
                if principal_balance <= 0.005 and all(
                    float(item["remaining_amount"]) <= 0.005 for item in obligations
                ):
                    break
            else:
                pending_events.append(event)

        for event in sorted(pending_events, key=lambda item: item["payment_date"]):
            if event["payment_date"] <= cutoff:
                principal_balance = apply_event(event, principal_balance)

        for obligation in obligations:
            amount_paid = _money(float(obligation["amount_paid"]))
            due_amount = float(obligation["scheduled_amount"])
            due_date = obligation["scheduled_due_date"]
            payment_date = obligation["last_payment_date"]
            remaining = max(0.0, due_amount - amount_paid)
            if remaining <= 0.005:
                status = "Paid"
                days_late = max(0, (payment_date - due_date).days) if payment_date else 0
            elif amount_paid > 0:
                status = "Partially paid"
                days_late = max(0, (cutoff - due_date).days)
            elif cutoff > due_date:
                status = "Overdue"
                days_late = (cutoff - due_date).days
            else:
                status = "Unpaid"
                days_late = 0
            repayment_rows.append(
                {
                    "repayment_id": obligation["repayment_id"],
                    "loan_id": obligation["loan_id"],
                    "scheduled_due_date": due_date,
                    "actual_payment_date": payment_date,
                    "scheduled_amount": _money(due_amount),
                    "amount_paid": amount_paid,
                    "repayment_status": status,
                    "days_late": days_late,
                    "payment_method": obligation["payment_method"],
                    "created_at": datetime.combine(due_date, time(hour=12)),
                }
            )

    repayments = pd.DataFrame(repayment_rows, columns=REPAYMENT_COLUMNS)
    installments = pd.DataFrame(installment_rows, columns=INSTALLMENT_COLUMNS)
    payment_events = pd.DataFrame(payment_event_rows, columns=PAYMENT_EVENT_COLUMNS)
    allocations = pd.DataFrame(allocation_rows, columns=ALLOCATION_COLUMNS)
    if repayments["repayment_id"].duplicated().any():
        raise RuntimeError("repayment_id generation produced duplicate identifiers")
    return RepaymentSimulation(repayments, installments, payment_events, allocations)


def generate_repayments(
    loans: pd.DataFrame,
    customers: pd.DataFrame,
    config: GenerationConfig,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Return only the repayments core dataset for direct dataset generation."""
    return simulate_repayment_history(loans, customers, config, rng).repayments
