"""Select alert-linked investigations and simulate their review dates/outcomes."""

from datetime import date, datetime, timedelta
from math import floor

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from bank_risk_data.config import GenerationConfig

INVESTIGATION_COLUMNS = [
    "investigation_id",
    "alert_id",
    "assigned_date",
    "investigation_start_date",
    "investigation_closed_date",
    "investigation_status",
    "investigation_outcome",
    "investigation_notes",
    "evidence_reviewed",
    "escalation_flag",
    "investigation_duration_days",
    "created_at",
]


class InvestigationRecord(BaseModel):
    """Validated row contract for investigations.csv."""

    model_config = ConfigDict(extra="forbid")

    investigation_id: str = Field(min_length=1)
    alert_id: str = Field(min_length=1)
    assigned_date: date
    investigation_start_date: date
    investigation_closed_date: date | None
    investigation_status: str = Field(pattern=r"^(Open|In progress|Closed)$")
    investigation_outcome: str | None
    investigation_notes: str = Field(min_length=1)
    evidence_reviewed: bool
    escalation_flag: bool
    investigation_duration_days: int | None = Field(default=None, ge=0)
    created_at: datetime


def _validate_inputs(
    alerts: pd.DataFrame,
    transactions: pd.DataFrame,
) -> pd.DataFrame:
    required_alert = {"alert_id", "customer_id", "transaction_id", "rule_id", "alert_timestamp"}
    required_transaction = {
        "transaction_id",
        "customer_id",
        "transaction_timestamp",
        "transaction_type",
        "transaction_direction",
        "amount",
        "counterparty_country",
    }
    missing_alerts = required_alert - set(alerts.columns)
    missing_transactions = required_transaction - set(transactions.columns)
    if missing_alerts:
        raise ValueError(f"alerts is missing columns: {sorted(missing_alerts)}")
    if missing_transactions:
        raise ValueError(f"transactions is missing columns: {sorted(missing_transactions)}")
    for frame, key, label in (
        (alerts, "alert_id", "alert"),
        (transactions, "transaction_id", "transaction"),
    ):
        if frame[key].isna().any() or frame[key].duplicated().any():
            raise ValueError(f"{label} {key} values must be present and unique")
    if not alerts["transaction_id"].isin(transactions["transaction_id"]).all():
        raise ValueError("alerts contains transaction_id values not found in transactions")
    prepared = alerts.copy()
    prepared["alert_timestamp"] = pd.to_datetime(prepared["alert_timestamp"], errors="coerce")
    if prepared["alert_timestamp"].isna().any():
        raise ValueError("alert_timestamp values must be valid datetimes")
    transaction_index = transactions.set_index("transaction_id")
    transaction_customers = prepared["transaction_id"].map(transaction_index["customer_id"])
    if not prepared["customer_id"].eq(transaction_customers).all():
        raise ValueError("alert customer_id does not match its triggering transaction")
    transaction_times = pd.to_datetime(
        prepared["transaction_id"].map(transaction_index["transaction_timestamp"]),
        errors="coerce",
    )
    if transaction_times.isna().any() or prepared["alert_timestamp"].lt(transaction_times).any():
        raise ValueError("alerts cannot precede their triggering transaction")
    return prepared.sort_values(["alert_timestamp", "alert_id"], kind="stable").reset_index(drop=True)


def generate_investigations(
    alerts: pd.DataFrame,
    transactions: pd.DataFrame,
    config: GenerationConfig,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Create the configured review sample with reproducible dates and outcomes.

    Investigations are selected uniformly from actual alerts without replacement.
    Closed cases are selected only from alerts with enough time left in the
    reporting period to fit the configured maximum assignment, start, and closure
    delays. Open cases may be selected from the full remaining alert population.
    """
    prepared_alerts = _validate_inputs(alerts, transactions)
    settings = config.investigation_generation
    target = floor(len(prepared_alerts) * settings.investigation_rate + 0.5)
    closed_count = floor(target * settings.closed_share + 0.5)
    open_count = target - closed_count
    if len(prepared_alerts) < target:
        raise ValueError(
            f"cannot select {target} investigations from only {len(prepared_alerts)} alerts"
        )

    report_end = config.dates.reporting_end
    latest_closed_alert_date = report_end - timedelta(
        days=(
            settings.assignment_delay_days_max
            + settings.start_delay_days_max
            + settings.closure_delay_days_max
        )
    )
    prepared_alerts["alert_date"] = prepared_alerts["alert_timestamp"].dt.date
    close_eligible = prepared_alerts[prepared_alerts["alert_date"] <= latest_closed_alert_date]
    if len(close_eligible) < closed_count:
        raise ValueError(
            "not enough alerts early enough in the reporting period to create the "
            f"configured {closed_count} closed investigations"
        )

    closed_positions = rng.choice(
        close_eligible.index.to_numpy(), size=closed_count, replace=False
    )
    selected_closed = prepared_alerts.loc[closed_positions]
    remaining = prepared_alerts.drop(index=closed_positions)
    if len(remaining) < open_count:
        raise ValueError("not enough unselected alerts to create the configured open cases")
    open_positions = rng.choice(remaining.index.to_numpy(), size=open_count, replace=False)
    selected_open = prepared_alerts.loc[open_positions]

    transaction_by_id = transactions.set_index("transaction_id", drop=False)
    closed_outcomes = list(settings.closed_outcome_distribution)
    closed_probabilities = list(settings.closed_outcome_distribution.values())
    open_statuses = list(settings.open_status_distribution)
    open_probabilities = list(settings.open_status_distribution.values())
    records: list[dict] = []
    selected = [(row, True) for _, row in selected_closed.iterrows()] + [
        (row, False) for _, row in selected_open.iterrows()
    ]
    selected.sort(key=lambda item: (item[0]["alert_timestamp"], item[0]["alert_id"]))

    for sequence, (alert, is_closed) in enumerate(selected, start=1):
        transaction = transaction_by_id.loc[alert["transaction_id"]]
        alert_date = pd.Timestamp(alert["alert_timestamp"]).date()
        assignment_delay = int(rng.integers(0, settings.assignment_delay_days_max + 1))
        assigned_date = alert_date + timedelta(days=assignment_delay)
        start_delay = int(rng.integers(0, settings.start_delay_days_max + 1))
        start_date = assigned_date + timedelta(days=start_delay)
        if is_closed:
            outcome = str(rng.choice(closed_outcomes, p=closed_probabilities))
            maximum_closure_delay = min(
                settings.closure_delay_days_max,
                (report_end - start_date).days,
            )
            if maximum_closure_delay < settings.closure_delay_days_min:
                raise ValueError("closed investigation has no valid closure date in reporting period")
            duration = int(
                rng.integers(settings.closure_delay_days_min, maximum_closure_delay + 1)
            )
            closed_date = start_date + timedelta(days=duration)
            status = "Closed"
            escalation = outcome == "Escalated"
        else:
            outcome = None
            duration = None
            closed_date = None
            status = str(rng.choice(open_statuses, p=open_probabilities))
            escalation = False

        notes = (
            f"Reviewed alert {alert['alert_id']} for {alert['rule_id']}. Evidence includes "
            f"triggering transaction {transaction['transaction_id']}: "
            f"{transaction['transaction_type']} {transaction['transaction_direction']} "
            f"£{float(transaction['amount']):.2f} to/from "
            f"{transaction['counterparty_country']}. "
        )
        notes += (
            f"Synthetic review outcome: {outcome}." if is_closed else "Review remains open."
        )
        record = {
            "investigation_id": f"INV{sequence:07d}",
            "alert_id": alert["alert_id"],
            "assigned_date": assigned_date,
            "investigation_start_date": start_date,
            "investigation_closed_date": closed_date,
            "investigation_status": status,
            "investigation_outcome": outcome,
            "investigation_notes": notes,
            "evidence_reviewed": True,
            "escalation_flag": escalation,
            "investigation_duration_days": duration,
            "created_at": pd.Timestamp(start_date),
        }
        records.append(InvestigationRecord.model_validate(record).model_dump())

    investigations = pd.DataFrame.from_records(records, columns=INVESTIGATION_COLUMNS)
    if investigations["investigation_id"].duplicated().any():
        raise ValueError("generated investigation_id values are not unique")
    if investigations["alert_id"].duplicated().any():
        raise ValueError("an alert can have no more than one investigation")
    if len(investigations) != target:
        raise ValueError("generated investigation count does not match configured rate")
    return investigations
