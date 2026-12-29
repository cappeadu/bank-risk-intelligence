from copy import deepcopy

import numpy as np
import pandas as pd
import pytest

from bank_risk_data.config import load_generation_config
from bank_risk_data.generators.customers import generate_customers
from bank_risk_data.generators.loan_history import generate_loan_history
from bank_risk_data.generators.loan_performance import LOAN_COLUMNS
from bank_risk_data.generators.loans import generate_loans
from bank_risk_data.generators.repayments import REPAYMENT_COLUMNS
from bank_risk_data.generators.snapshots import SNAPSHOT_COLUMNS


@pytest.fixture(scope="module")
def generated_stage():
    config = load_generation_config("config/generation_config.yaml")
    rng = np.random.default_rng(config.project.random_seed)
    customers = generate_customers(config, rng)
    contract_loans = generate_loans(customers, config, rng)
    history_rng_state = deepcopy(rng.bit_generator.state)
    stage_rng = np.random.default_rng()
    stage_rng.bit_generator.state = deepcopy(history_rng_state)
    stage = generate_loan_history(contract_loans, customers, config, stage_rng)
    return config, customers, contract_loans, stage, history_rng_state


def test_loan_history_schemas_ids_and_foreign_keys(generated_stage):
    config, customers, contract_loans, stage, _ = generated_stage
    loans = stage.loans
    repayments = stage.repayments
    snapshots = stage.loan_monthly_snapshots

    assert len(loans) == config.record_targets.loans
    assert loans.columns.tolist() == LOAN_COLUMNS
    assert loans["loan_id"].is_unique
    assert set(loans["customer_id"]).issubset(set(customers["customer_id"]))

    assert repayments.columns.tolist() == REPAYMENT_COLUMNS
    assert repayments["repayment_id"].is_unique
    assert set(repayments["loan_id"]).issubset(set(loans["loan_id"]))
    assert snapshots.columns.tolist() == SNAPSHOT_COLUMNS
    assert snapshots["snapshot_id"].is_unique
    assert not snapshots.duplicated(["loan_id", "snapshot_date"]).any()
    assert set(snapshots["loan_id"]) == set(loans["loan_id"])
    assert set(contract_loans["loan_id"]) == set(loans["loan_id"])


def test_repayment_dates_statuses_and_amounts_reconcile(generated_stage):
    config, _, _, stage, _ = generated_stage
    repayments = stage.repayments

    due_dates = pd.to_datetime(repayments["scheduled_due_date"])
    origination_by_loan = stage.loans.set_index("loan_id")["origination_date"]
    assert (due_dates <= pd.Timestamp(config.dates.reporting_end)).all()
    assert all(
        due >= pd.Timestamp(origination_by_loan[loan_id])
        for loan_id, due in zip(repayments["loan_id"], due_dates)
    )
    assert (repayments["scheduled_amount"] > 0).all()
    assert (repayments["amount_paid"] >= 0).all()
    # A late cash event can become a principal prepayment after the final due;
    # the corresponding repayment row can then exceed its scheduled amount.
    assert set(repayments["repayment_status"]).issubset(
        {"Paid", "Partially paid", "Unpaid", "Overdue"}
    )
    assert repayments.loc[
        repayments["repayment_status"].isin(["Unpaid", "Overdue"]),
        "actual_payment_date",
    ].isna().all()
    assert repayments.loc[
        repayments["repayment_status"].isin(["Unpaid", "Overdue"]), "amount_paid"
    ].eq(0).all()
    paid_dates = pd.to_datetime(repayments["actual_payment_date"].dropna())
    paid_due_dates = pd.to_datetime(
        repayments.loc[repayments["actual_payment_date"].notna(), "scheduled_due_date"]
    )
    assert (paid_dates.to_numpy() >= paid_due_dates.to_numpy()).all()
    assert set(repayments["payment_method"]).issubset(
        set(config.repayment_generation.payment_method_distribution)
    )


def test_snapshots_default_dates_and_final_loan_fields_reconcile(generated_stage):
    _, _, _, stage, _ = generated_stage
    loans = stage.loans.set_index("loan_id")
    repayments = stage.repayments
    snapshots = stage.loan_monthly_snapshots

    assert snapshots["snapshot_date"].map(lambda value: value.day).eq(
        snapshots["snapshot_date"].map(
            lambda value: pd.Period(value, freq="M").days_in_month
        )
    ).all()
    assert (snapshots["days_past_due"] >= 0).all()
    assert (snapshots["arrears_amount"] >= 0).all()
    assert (snapshots["opening_balance"] >= snapshots["closing_balance"]).all()
    assert (snapshots["closing_balance"] >= 0).all()
    assert (snapshots["actual_payment"] >= 0).all()
    assert (snapshots["scheduled_payment"] >= 0).all()

    paid_in_snapshots = snapshots.groupby("loan_id")["actual_payment"].sum()
    loan_ids = loans.index
    paid_in_repayments = repayments.groupby("loan_id")["amount_paid"].sum()
    pd.testing.assert_series_equal(
        paid_in_snapshots.reindex(loan_ids, fill_value=0.0).rename("amount_paid"),
        paid_in_repayments.reindex(loan_ids, fill_value=0.0),
        check_names=True,
        atol=0.02,
    )

    ordered = snapshots.sort_values(["loan_id", "snapshot_date"])
    previous_closing = ordered.groupby("loan_id")["closing_balance"].shift()
    has_previous = previous_closing.notna()
    assert np.allclose(
        ordered.loc[has_previous, "opening_balance"],
        previous_closing.loc[has_previous],
        atol=0.01,
    )

    latest = ordered.groupby("loan_id", sort=False).tail(1).set_index("loan_id")
    first_default = (
        snapshots.loc[snapshots["days_past_due"] >= 90]
        .groupby("loan_id")["snapshot_date"]
        .min()
        .reindex(loan_ids)
    )
    assert loans["default_flag"].equals(first_default.notna().rename("default_flag"))
    pd.testing.assert_series_equal(
        loans["default_date"], first_default.rename("default_date"),
        check_dtype=False,
    )
    for field in ("loan_status", "days_past_due"):
        pd.testing.assert_series_equal(
            loans[field], latest[field].reindex(loan_ids).rename(field),
            check_dtype=False,
        )
    assert np.allclose(
        loans["outstanding_balance"],
        latest["closing_balance"].reindex(loan_ids),
        atol=0.01,
    )
    assert np.allclose(
        loans["total_amount_repaid"],
        paid_in_repayments.reindex(loan_ids, fill_value=0.0),
        atol=0.01,
    )


def test_loan_history_repeats_with_same_seed(generated_stage):
    config, customers, loans, first, history_rng_state = generated_stage
    rng = np.random.default_rng()
    rng.bit_generator.state = deepcopy(history_rng_state)
    second = generate_loan_history(loans, customers, config, rng)
    pd.testing.assert_frame_equal(first.loans, second.loans)
    pd.testing.assert_frame_equal(first.repayments, second.repayments)
    pd.testing.assert_frame_equal(
        first.loan_monthly_snapshots, second.loan_monthly_snapshots
    )


def test_repayment_generation_rejects_broken_customer_links(generated_stage):
    config, customers, contract_loans, _, _ = generated_stage
    invalid_loans = contract_loans.copy()
    invalid_loans.loc[0, "customer_id"] = "CUST999999"

    from bank_risk_data.generators.repayments import simulate_repayment_history

    with pytest.raises(ValueError, match="customer_id must refer"):
        simulate_repayment_history(
            invalid_loans,
            customers,
            config,
            np.random.default_rng(config.project.random_seed),
        )
