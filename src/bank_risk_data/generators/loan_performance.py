"""Derive loan-level performance fields from repayments and snapshots."""

import pandas as pd

from bank_risk_data.config import GenerationConfig

LOAN_COLUMNS = [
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
    "loan_status",
    "outstanding_balance",
    "total_amount_repaid",
    "days_past_due",
    "default_flag",
    "default_date",
    "created_at",
]


def derive_loan_performance(
    loans: pd.DataFrame,
    repayments: pd.DataFrame,
    snapshots: pd.DataFrame,
    config: GenerationConfig,
) -> pd.DataFrame:
    """Append the 31 Dec 2025 loan status and history-derived default label."""
    required_loan_fields = set(LOAN_COLUMNS) - {
        "loan_status",
        "outstanding_balance",
        "total_amount_repaid",
        "days_past_due",
        "default_flag",
        "default_date",
    }
    missing = required_loan_fields - set(loans.columns)
    if missing:
        raise ValueError(f"loans is missing required columns: {sorted(missing)}")
    required_snapshot_fields = {
        "loan_id",
        "snapshot_date",
        "closing_balance",
        "days_past_due",
        "default_flag",
        "loan_status",
    }
    missing_snapshots = required_snapshot_fields - set(snapshots.columns)
    if missing_snapshots:
        raise ValueError(
            f"snapshots is missing required columns: {sorted(missing_snapshots)}"
        )
    if loans["loan_id"].isna().any() or loans["loan_id"].duplicated().any():
        raise ValueError("loan_id values must be present and unique")
    if snapshots.duplicated(["loan_id", "snapshot_date"]).any():
        raise ValueError("snapshots must be unique by loan_id and snapshot_date")
    if not set(snapshots["loan_id"]).issubset(set(loans["loan_id"])):
        raise ValueError("snapshot loan_id values must refer to supplied loans")
    if not set(loans["loan_id"]).issubset(set(snapshots["loan_id"])):
        raise ValueError("every loan must have at least one monthly snapshot")
    if not set(repayments["loan_id"]).issubset(set(loans["loan_id"])):
        raise ValueError("repayment loan_id values must refer to supplied loans")

    cutoff = config.dates.reporting_end
    histories = snapshots.copy()
    histories["snapshot_date"] = pd.to_datetime(histories["snapshot_date"]).dt.date
    histories = histories[histories["snapshot_date"] <= cutoff]
    if histories.empty:
        raise ValueError("no loan snapshots fall on or before the reporting cutoff")

    latest = histories.sort_values("snapshot_date").groupby("loan_id", sort=False).tail(1)
    latest_by_loan = latest.set_index("loan_id")
    default_dates = (
        histories[histories["days_past_due"] >= 90]
        .groupby("loan_id")["snapshot_date"]
        .min()
    )
    repaid_by_loan = repayments.groupby("loan_id")["amount_paid"].sum()

    result = loans.copy()
    result["loan_status"] = result["loan_id"].map(latest_by_loan["loan_status"])
    result["outstanding_balance"] = result["loan_id"].map(
        latest_by_loan["closing_balance"]
    )
    result["total_amount_repaid"] = result["loan_id"].map(repaid_by_loan).fillna(0.0)
    result["days_past_due"] = result["loan_id"].map(
        latest_by_loan["days_past_due"]
    )
    result["default_flag"] = result["loan_id"].map(
        histories.groupby("loan_id")["default_flag"].max()
    ).fillna(False).astype(bool)
    result["default_date"] = result["loan_id"].map(default_dates)

    if result["loan_status"].isna().any() or result["days_past_due"].isna().any():
        raise RuntimeError("derived latest loan performance is incomplete")
    if result["default_flag"].ne(result["default_date"].notna()).any():
        raise RuntimeError("default_flag and default_date do not reconcile")
    if (result["outstanding_balance"] < 0).any() or (result["total_amount_repaid"] < 0).any():
        raise RuntimeError("derived loan balances and repayments must be non-negative")
    return result[LOAN_COLUMNS]
