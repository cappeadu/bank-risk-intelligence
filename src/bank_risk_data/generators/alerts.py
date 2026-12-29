"""Evaluate configured transaction-monitoring rules and create linked alerts."""

import logging
from datetime import datetime
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from bank_risk_data.config import GenerationConfig

ALERT_COLUMNS = [
    "alert_id",
    "customer_id",
    "transaction_id",
    "rule_id",
    "alert_timestamp",
    "alert_category",
    "severity",
    "alert_description",
    "alert_status",
    "priority_score",
    "created_at",
]

_TRANSACTION_INPUT_COLUMNS = {
    "transaction_id",
    "customer_id",
    "transaction_timestamp",
    "transaction_type",
    "transaction_direction",
    "amount",
    "currency",
    "counterparty_id",
    "counterparty_country",
    "transaction_status",
    "currency",
}
_RULE_INPUT_COLUMNS = {
    "rule_id",
    "rule_name",
    "rule_category",
    "rule_description",
    "threshold_value",
    "lookback_period_hours",
    "severity",
    "active_flag",
    "effective_from",
    "effective_to",
}
_SEVERITY_SCORE = {"Low": 25, "Medium": 50, "High": 75, "Critical": 100}
logger = logging.getLogger(__name__)


class AlertRecord(BaseModel):
    """Validated row contract for alerts.csv."""

    model_config = ConfigDict(extra="forbid")

    alert_id: str = Field(min_length=1)
    customer_id: str = Field(min_length=1)
    transaction_id: str = Field(min_length=1)
    rule_id: str = Field(pattern=r"^RULE\d{3}$")
    alert_timestamp: datetime
    alert_category: Literal["value", "velocity", "cash", "geography", "dormancy", "other"]
    severity: Literal["Low", "Medium", "High", "Critical"]
    alert_description: str = Field(min_length=1)
    alert_status: Literal["New"]
    priority_score: int = Field(ge=0, le=100)
    created_at: datetime


def _validate_inputs(
    transactions: pd.DataFrame,
    monitoring_rules: pd.DataFrame,
    customers: pd.DataFrame,
) -> pd.DataFrame:
    missing = _TRANSACTION_INPUT_COLUMNS - set(transactions.columns)
    if missing:
        raise ValueError(f"transactions is missing columns: {sorted(missing)}")
    if "customer_id" not in customers.columns:
        raise ValueError("customers is missing customer_id")
    missing_rules = _RULE_INPUT_COLUMNS - set(monitoring_rules.columns)
    if missing_rules:
        raise ValueError(f"monitoring_rules is missing columns: {sorted(missing_rules)}")
    for frame, key, label in (
        (transactions, "transaction_id", "transaction"),
        (customers, "customer_id", "customer"),
        (monitoring_rules, "rule_id", "monitoring rule"),
    ):
        if frame[key].isna().any() or frame[key].duplicated().any():
            raise ValueError(f"{label} {key} values must be present and unique")
    unknown_customers = set(transactions["customer_id"]) - set(customers["customer_id"])
    if unknown_customers:
        raise ValueError(f"transactions contains unknown customer_id values: {len(unknown_customers)}")

    prepared = transactions.copy()
    prepared["transaction_timestamp"] = pd.to_datetime(
        prepared["transaction_timestamp"], errors="coerce"
    )
    if prepared["transaction_timestamp"].isna().any():
        raise ValueError("transaction_timestamp values must be valid datetimes")
    amounts = pd.to_numeric(prepared["amount"], errors="coerce")
    if amounts.isna().any() or not np.isfinite(amounts.to_numpy(dtype=float)).all() or (amounts <= 0).any():
        raise ValueError("transaction amounts must be finite and greater than zero")
    if not prepared["currency"].eq("GBP").all():
        raise ValueError("monitoring rules in this project require GBP transactions")
    return prepared.sort_values(
        ["customer_id", "transaction_timestamp", "transaction_id"], kind="stable"
    ).reset_index(drop=True)


def _rule_is_active(rule: dict, timestamp: pd.Timestamp) -> bool:
    if not bool(rule["active_flag"]):
        return False
    event_date = timestamp.date()
    effective_from = pd.Timestamp(rule["effective_from"]).date()
    effective_to = rule["effective_to"]
    return event_date >= effective_from and (
        pd.isna(effective_to) or event_date <= pd.Timestamp(effective_to).date()
    )


def _window_crossings(
    rows: pd.DataFrame,
    lookback_hours: float,
    qualifies,
) -> list[dict]:
    """Return the first transaction that makes each customer window qualify."""
    if rows.empty:
        return []
    width_ns = pd.Timedelta(hours=lookback_hours).value
    results: list[dict] = []
    for _, group in rows.groupby("customer_id", sort=False):
        group = group.sort_values("transaction_timestamp", kind="stable")
        timestamps = group["transaction_timestamp"].to_numpy(dtype="datetime64[ns]").view("int64")
        starts = np.searchsorted(timestamps, timestamps - width_ns, side="left")
        matched = np.asarray(qualifies(group, starts), dtype=bool)
        crossing = matched & ~np.r_[False, matched[:-1]]
        results.extend(group.iloc[np.flatnonzero(crossing)].to_dict("records"))
    return results


def _window_counts(size: int, starts: np.ndarray) -> np.ndarray:
    return np.arange(1, size + 1) - starts


def _window_sums(values: np.ndarray, starts: np.ndarray) -> np.ndarray:
    prefix = np.r_[0.0, np.cumsum(values, dtype=float)]
    ends = np.arange(1, len(values) + 1)
    return prefix[ends] - prefix[starts]


def _rule_matches(
    transactions: pd.DataFrame,
    rule: dict,
    config: GenerationConfig,
) -> list[dict]:
    rule_id = rule["rule_id"]
    threshold = float(rule["threshold_value"])
    lookback = float(rule["lookback_period_hours"])
    completed = transactions[transactions["transaction_status"] == "Completed"]

    if rule_id == "RULE001":
        rows = completed[
            completed["transaction_type"].eq("Transfer")
            & completed["transaction_direction"].eq("Debit")
            & completed["amount"].ge(threshold)
        ]
        return rows.to_dict("records")
    if rule_id == "RULE002":
        rows = completed[
            completed["transaction_type"].eq("Cash deposit")
            & completed["amount"].ge(threshold)
        ]
        return rows.to_dict("records")
    if rule_id == "RULE003":
        rows = completed[
            completed["transaction_type"].eq("Cash withdrawal")
            & completed["amount"].ge(threshold)
        ]
        return rows.to_dict("records")
    if rule_id in {"RULE004", "RULE005"}:
        direction = "Debit" if rule_id == "RULE004" else "Credit"
        rows = completed[completed["transaction_direction"].eq(direction)]
        return _window_crossings(
            rows,
            lookback,
            lambda group, starts: _window_counts(len(group), starts) >= threshold,
        )
    if rule_id == "RULE006":
        rows = completed[completed["transaction_type"].eq("Cash deposit")]
        return _window_crossings(
            rows,
            lookback,
            lambda group, starts: _window_counts(len(group), starts) >= threshold,
        )
    if rule_id == "RULE007":
        rows = completed[
            completed["transaction_type"].eq("Cash deposit")
            & completed["amount"].lt(
                config.transaction_generation.structuring_transaction_cap_gbp
            )
        ]

        def structuring(group: pd.DataFrame, starts: np.ndarray) -> np.ndarray:
            count = _window_counts(len(group), starts)
            rolling_starts = np.maximum(starts, np.arange(1, len(group) + 1) - 5)
            amount = _window_sums(group["amount"].to_numpy(dtype=float), rolling_starts)
            return (count >= 5) & (amount >= threshold)

        return _window_crossings(rows, lookback, structuring)
    if rule_id == "RULE008":
        gaps = completed.groupby("customer_id", sort=False)["transaction_timestamp"].diff()
        return completed.loc[gaps.ge(pd.Timedelta(days=threshold))].to_dict("records")
    if rule_id == "RULE009":
        domestic = config.transaction_generation.domestic_country_code
        matches: list[dict] = []
        width_ns = pd.Timedelta(hours=lookback).value
        for _, group in completed.groupby("customer_id", sort=False):
            group = group.sort_values("transaction_timestamp", kind="stable")
            timestamps = group["transaction_timestamp"].to_numpy(
                dtype="datetime64[ns]"
            ).view("int64")
            domestic_flags = group["counterparty_country"].eq(domestic).to_numpy(dtype=np.int64)
            prefix = np.r_[0, np.cumsum(domestic_flags)]
            ends = np.arange(len(group))
            lookback_starts = np.searchsorted(
                timestamps, timestamps - width_ns, side="left"
            )
            starts = np.maximum(lookback_starts, ends - 20)
            counts = ends - starts
            domestic_counts = prefix[ends] - prefix[starts]
            share = domestic_counts / np.maximum(counts, 1)
            matched = (
                (counts >= 3)
                & (share >= 0.8)
                & group["counterparty_country"].ne(domestic).to_numpy()
            )
            matches.extend(group.iloc[np.flatnonzero(matched)].to_dict("records"))
        return matches
    if rule_id == "RULE010":
        width_ns = pd.Timedelta(hours=lookback).value
        matches: list[dict] = []
        for _, group in completed.groupby("customer_id", sort=False):
            group = group.sort_values("transaction_timestamp", kind="stable")
            timestamps = group["transaction_timestamp"].to_numpy(dtype="datetime64[ns]").view("int64")
            amounts = group["amount"].to_numpy(dtype=float)
            starts = np.searchsorted(timestamps, timestamps - width_ns, side="left")
            matched = np.zeros(len(group), dtype=bool)
            for right, left in enumerate(starts):
                previous_amounts = amounts[left:right]
                if len(previous_amounts) >= 3:
                    matched[right] = amounts[right] >= threshold * np.median(previous_amounts)
            matches.extend(group.iloc[np.flatnonzero(matched)].to_dict("records"))
        return matches
    if rule_id == "RULE011":
        rows = completed[
            completed["transaction_type"].eq("Transfer")
            & completed["counterparty_country"].ne(config.transaction_generation.domestic_country_code)
            & completed["amount"].ge(threshold)
        ]
        return rows.to_dict("records")
    if rule_id == "RULE012":
        return _window_crossings(
            completed,
            lookback,
            lambda group, starts: _window_counts(len(group), starts) >= threshold,
        )
    if rule_id == "RULE013":
        matches = []
        for _, group in completed.groupby("customer_id", sort=False):
            group = group.sort_values("transaction_timestamp", kind="stable")
            timestamps = group["transaction_timestamp"].to_numpy(dtype="datetime64[ns]")
            timestamps = timestamps.view("int64")
            width_ns = pd.Timedelta(hours=lookback).value
            counterparties = group["counterparty_id"].to_numpy()
            left = 0
            seen: dict[object, int] = {}
            latched = False
            for right, timestamp in enumerate(timestamps):
                while left <= right and timestamp - timestamps[left] > width_ns:
                    old_counterparty = counterparties[left]
                    seen[old_counterparty] -= 1
                    if seen[old_counterparty] == 0:
                        del seen[old_counterparty]
                    left += 1
                new_counterparty = counterparties[right]
                seen[new_counterparty] = seen.get(new_counterparty, 0) + 1
                matched = len(seen) >= threshold
                if matched and not latched:
                    matches.append(group.iloc[right].to_dict())
                latched = matched
        return matches
    if rule_id == "RULE014":
        cash_types = {"Cash deposit", "Cash withdrawal"}

        def cash_ratio(group: pd.DataFrame, starts: np.ndarray) -> np.ndarray:
            count = _window_counts(len(group), starts)
            cash_flags = group["transaction_type"].isin(cash_types).to_numpy(dtype=float)
            cash_count = _window_sums(cash_flags, starts)
            return (count >= 5) & (cash_count / count >= threshold)

        return _window_crossings(completed, lookback, cash_ratio)
    if rule_id == "RULE015":
        failed = transactions[
            transactions["transaction_status"].isin({"Declined", "Reversed"})
        ]
        return _window_crossings(
            failed,
            lookback,
            lambda group, starts: _window_counts(len(group), starts) >= threshold,
        )
    raise ValueError(f"no evaluator is implemented for monitoring rule {rule_id}")


def evaluate_monitoring_rules(
    transactions: pd.DataFrame,
    monitoring_rules: pd.DataFrame,
    customers: pd.DataFrame,
    config: GenerationConfig,
) -> pd.DataFrame:
    """Create one alert per actual rule match, retaining its triggering transaction.

    A rolling rule creates one alert when its condition first becomes true in a
    customer window. It can create another after the window condition resets.
    Single-transaction rules create an alert for every matching transaction.
    The synthetic ``generation_scenario`` column is intentionally not read.
    """
    prepared = _validate_inputs(transactions, monitoring_rules, customers)
    rules = monitoring_rules.to_dict("records")
    candidates: list[tuple[dict, dict]] = []
    for rule in rules:
        matches = _rule_matches(prepared, rule, config)
        logger.info("Rule %s evaluated; %s matching transaction(s)", rule["rule_id"], len(matches))
        for transaction in matches:
            if _rule_is_active(rule, transaction["transaction_timestamp"]):
                candidates.append((rule, transaction))

    candidates.sort(
        key=lambda candidate: (
            candidate[1]["transaction_timestamp"],
            candidate[1]["transaction_id"],
            candidate[0]["rule_id"],
        )
    )
    records = []
    for sequence, (rule, transaction) in enumerate(candidates, start=1):
        timestamp = transaction["transaction_timestamp"]
        description = (
            f"{rule['rule_name']} matched transaction {transaction['transaction_id']}: "
            f"{transaction['transaction_type']} {transaction['transaction_direction']} "
            f"£{transaction['amount']:.2f} via {transaction['counterparty_country']} "
            f"on {timestamp:%Y-%m-%d %H:%M:%S}. Rule: {rule['rule_description']}"
        )
        record = {
            "alert_id": f"ALERT{sequence:07d}",
            "customer_id": transaction["customer_id"],
            "transaction_id": transaction["transaction_id"],
            "rule_id": rule["rule_id"],
            "alert_timestamp": timestamp,
            "alert_category": rule["rule_category"],
            "severity": rule["severity"],
            "alert_description": description,
            "alert_status": "New",
            "priority_score": _SEVERITY_SCORE[rule["severity"]],
            "created_at": timestamp,
        }
        records.append(AlertRecord.model_validate(record).model_dump())

    alerts = pd.DataFrame.from_records(records, columns=ALERT_COLUMNS)
    if alerts["alert_id"].duplicated().any():
        raise ValueError("generated alert_id values are not unique")
    if len(alerts):
        if not alerts["transaction_id"].isin(prepared["transaction_id"]).all():
            raise ValueError("generated alerts contain an unknown transaction_id")
        rule_by_id = monitoring_rules.set_index("rule_id")
        if not alerts["rule_id"].isin(rule_by_id.index).all():
            raise ValueError("generated alerts contain an unknown rule_id")
        if (alerts["alert_timestamp"] < alerts["transaction_id"].map(
            prepared.set_index("transaction_id")["transaction_timestamp"]
        ).to_numpy()).any():
            raise ValueError("alert timestamps cannot precede their triggering transactions")
    return alerts
