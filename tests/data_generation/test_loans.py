from collections import Counter

import numpy as np
import pandas as pd
import pytest

from bank_risk_data.config import load_generation_config
from bank_risk_data.generators.common import add_months_clamped
from bank_risk_data.generators.customers import generate_customers
from bank_risk_data.generators.loans import LOAN_CONTRACT_COLUMNS, generate_loans


@pytest.fixture(scope="module")
def generated_inputs():
    config = load_generation_config("config/generation_config.yaml")
    rng = np.random.default_rng(config.project.random_seed)
    customers = generate_customers(config, rng)
    loans = generate_loans(customers, config, rng)
    return config, customers, loans


def test_loan_contract_counts_keys_and_customer_relationships(generated_inputs):
    config, customers, loans = generated_inputs

    assert len(loans) == config.record_targets.loans == 10_000
    assert loans.columns.tolist() == LOAN_CONTRACT_COLUMNS
    assert loans["loan_id"].is_unique
    assert set(loans["customer_id"]).issubset(set(customers["customer_id"]))

    actual_loans_per_customer = loans.groupby("customer_id").size().to_dict()
    all_counts = Counter(actual_loans_per_customer.values())
    all_counts[0] = len(customers) - len(actual_loans_per_customer)
    assert all_counts == Counter({0: 250, 1: 2_000, 2: 1_750, 3: 750, 9: 250})


def test_product_term_date_amount_and_apr_contract_rules(generated_inputs):
    config, customers, loans = generated_inputs
    customer_since = customers.set_index("customer_id")["customer_since"]
    products = {product.label: product for product in config.loan_generation.products}

    expected_product_counts = {
        "Credit-builder loan": 1_000,
        "Auto loan": 2_500,
        "Personal loan": 6_500,
    }
    assert loans["loan_product_type"].value_counts().to_dict() == expected_product_counts
    assert loans["loan_term_months"].value_counts().to_dict() == {
        12: 1_500,
        24: 2_000,
        36: 3_000,
        48: 2_000,
        60: 1_500,
    }

    for row in loans.itertuples(index=False):
        product = products[row.loan_product_type]
        assert config.dates.loan_origination_start <= row.origination_date
        assert row.origination_date <= config.dates.loan_origination_end
        assert row.origination_date >= customer_since[row.customer_id]
        assert row.maturity_date == add_months_clamped(
            row.origination_date, row.loan_term_months
        )
        assert product.amount_min <= row.loan_amount <= product.amount_max
        assert product.apr_min <= row.annual_interest_rate <= product.apr_max
        assert row.monthly_installment > 0
        monthly_rate = row.annual_interest_rate / 1200
        expected_installment = (
            row.loan_amount
            * monthly_rate
            / (1 - (1 + monthly_rate) ** -row.loan_term_months)
        )
        assert row.monthly_installment == pytest.approx(
            round(expected_installment, 2), abs=0.01
        )
        assert row.created_at.date() == row.origination_date


def test_loan_generator_rejects_invalid_customer_relationships(generated_inputs):
    config, customers, _ = generated_inputs
    duplicated = pd.concat([customers, customers.iloc[[0]]], ignore_index=True)

    with pytest.raises(ValueError, match="expected 5000 customers"):
        generate_loans(duplicated, config, np.random.default_rng(1))


def test_customer_and_loan_generation_reproduce_with_same_seed():
    config = load_generation_config("config/generation_config.yaml")

    def generate_pair():
        rng = np.random.default_rng(config.project.random_seed)
        customers = generate_customers(config, rng)
        loans = generate_loans(customers, config, rng)
        return customers, loans

    customers_first, loans_first = generate_pair()
    customers_second, loans_second = generate_pair()
    pd.testing.assert_frame_equal(customers_first, customers_second)
    pd.testing.assert_frame_equal(loans_first, loans_second)
