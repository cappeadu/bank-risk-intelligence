"""Validate generated dataset relationships and the financial-crime workflow."""

from collections import Counter
from datetime import date
from math import floor
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from bank_risk_data.config import GenerationConfig
from bank_risk_data.curation import CurationResult
from bank_risk_data.generators.alerts import evaluate_monitoring_rules
from bank_risk_data.generators.common import allocate_counts


class ValidationCheck(BaseModel):
    """One named validation result with observed evidence."""

    check_id: str
    status: Literal["passed", "warning", "failed"]
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ValidationReport(BaseModel):
    """Summary of integrity, date, business-rule, and count checks."""

    model_config = ConfigDict(frozen=True)

    overall_status: Literal["passed", "failed"]
    checks: list[ValidationCheck]

    @property
    def failed_checks(self) -> list[ValidationCheck]:
        return [check for check in self.checks if check.status == "failed"]

    @property
    def warning_checks(self) -> list[ValidationCheck]:
        return [check for check in self.checks if check.status == "warning"]


class DefectObservation(BaseModel):
    """Observed rate, detection result, and documented curation treatment."""

    defect_id: str
    configured_rate: float
    expected_count: int
    detected_count: int
    detected: bool
    curated_action_count: int
    curation_action: str


class DataQualityReport(BaseModel):
    """Evidence that raw defects were introduced and handled as specified."""

    overall_status: Literal["passed", "failed"]
    defects: list[DefectObservation]
    retained_known_missing_values: dict[str, int]


class GenerationSummary(BaseModel):
    """Seed, reporting dates, and actual row counts for both output layers."""

    random_seed: int
    reporting_start: date
    reporting_end: date
    row_counts: dict[str, dict[str, int]]
    output_directories: dict[str, str]


def _check(
    check_id: str,
    passed: bool,
    message: str,
    details: dict[str, Any] | None = None,
    *,
    warning: bool = False,
) -> ValidationCheck:
    return ValidationCheck(
        check_id=check_id,
        status="passed" if passed else ("warning" if warning else "failed"),
        message=message,
        details=details or {},
    )


def _expected_defect_count(row_count: int, rate: float) -> int:
    return floor(row_count * rate + 0.5)


def _month_periods(values: pd.Series) -> pd.Series:
    parsed = pd.to_datetime(values, errors="coerce")
    return parsed.dt.to_period("M")


def validate_curated_datasets(
    result: CurationResult,
    config: GenerationConfig,
) -> ValidationReport:
    """Run integrity and business-logic checks against curated data.

    The repayment count is recorded as a warning if it misses its approximate
    target. Repayment volume is determined by loan schedules over their
    observable lifetimes, and the user has accepted the generated count. Other
    required exact counts and the approximate snapshot target are enforced.
    Alert and investigation volumes are derived from rule matches and the
    configured investigation rates rather than obsolete fixed quotas.
    """
    if not isinstance(result, CurationResult):
        raise TypeError("result must be a CurationResult instance")
    if not isinstance(config, GenerationConfig):
        raise TypeError("config must be a validated GenerationConfig instance")

    data = result.curated_datasets.as_ordered_dict()
    raw = result.raw_datasets
    checks: list[ValidationCheck] = []

    primary_keys = {
        "customers": "customer_id",
        "loans": "loan_id",
        "repayments": "repayment_id",
        "loan_monthly_snapshots": "snapshot_id",
        "transactions": "transaction_id",
        "monitoring_rules": "rule_id",
        "alerts": "alert_id",
        "investigations": "investigation_id",
    }
    missing_schema = {
        name: [column for column in [key] if column not in data[name].columns]
        for name, key in primary_keys.items()
    }
    schema_ok = all(not columns for columns in missing_schema.values())
    checks.append(
        _check(
            "primary_key_columns_present",
            schema_ok,
            "Every core dataset has its primary-key column.",
            {"missing_columns": {k: v for k, v in missing_schema.items() if v}},
        )
    )
    primary_key_details: dict[str, dict[str, int]] = {}
    primary_keys_ok = schema_ok
    if schema_ok:
        for name, key in primary_keys.items():
            frame = data[name]
            missing_count = int(frame[key].isna().sum())
            duplicate_count = int(frame[key].duplicated().sum())
            primary_key_details[name] = {
                "rows": len(frame),
                "missing": missing_count,
                "duplicates": duplicate_count,
            }
            primary_keys_ok &= missing_count == 0 and duplicate_count == 0
    checks.append(
        _check(
            "primary_keys_unique",
            primary_keys_ok,
            "Curated primary keys are present and unique.",
            primary_key_details,
        )
    )

    fk_specs = [
        ("loans_customer", "loans", "customer_id", "customers", "customer_id"),
        ("repayments_loan", "repayments", "loan_id", "loans", "loan_id"),
        ("snapshots_loan", "loan_monthly_snapshots", "loan_id", "loans", "loan_id"),
        ("transactions_customer", "transactions", "customer_id", "customers", "customer_id"),
        ("alerts_customer", "alerts", "customer_id", "customers", "customer_id"),
        ("alerts_transaction", "alerts", "transaction_id", "transactions", "transaction_id"),
        ("alerts_rule", "alerts", "rule_id", "monitoring_rules", "rule_id"),
        ("investigations_alert", "investigations", "alert_id", "alerts", "alert_id"),
    ]
    fk_details: dict[str, dict[str, int]] = {}
    fks_ok = True
    for name, child_name, child_key, parent_name, parent_key in fk_specs:
        child = data[child_name]
        parent = data[parent_name]
        if child_key not in child or parent_key not in parent:
            invalid_count = len(child)
        else:
            invalid_count = int((child[child_key].isna() | ~child[child_key].isin(parent[parent_key])).sum())
        fk_details[name] = {"invalid_references": invalid_count}
        fks_ok &= invalid_count == 0
    checks.append(
        _check("foreign_keys_resolve", fks_ok, "All curated foreign-key references resolve.", fk_details)
    )

    exact_targets = {
        "customers": config.record_targets.customers,
        "loans": config.record_targets.loans,
        "transactions": config.record_targets.transactions,
        "monitoring_rules": config.record_targets.monitoring_rules,
    }
    for name, target in exact_targets.items():
        actual = len(data[name])
        checks.append(
            _check(
                f"count_{name}",
                actual == target,
                f"{name} count {'matches' if actual == target else 'does not match'} its exact target.",
                {"actual": actual, "target": target},
            )
        )
    for name in ("repayments", "loan_monthly_snapshots"):
        actual = len(data[name])
        target = getattr(config.record_targets, name)
        tolerance = config.record_targets.approximate_target_tolerance
        within = abs(actual - target) <= target * tolerance
        checks.append(
            _check(
                f"count_{name}",
                within,
                f"{name} count {'is' if within else 'is outside'} the configured approximate range.",
                {
                    "actual": actual,
                    "target": target,
                    "tolerance_fraction": tolerance,
                    "lower_bound": floor(target * (1 - tolerance)),
                    "upper_bound": floor(target * (1 + tolerance) + 0.5),
                    "accepted_repayment_volume": name == "repayments",
                },
                warning=name == "repayments" and not within,
            )
        )

    customers = data["customers"]
    loans = data["loans"]
    repayments = data["repayments"]
    snapshots = data["loan_monthly_snapshots"]
    transactions = data["transactions"]
    rules = data["monitoring_rules"]
    alerts = data["alerts"]
    investigations = data["investigations"]

    date_checks: dict[str, bool] = {}
    transaction_dates = pd.to_datetime(transactions["transaction_timestamp"], errors="coerce")
    date_checks["transactions_within_reporting_period"] = bool(
        transaction_dates.notna().all()
        and transaction_dates.between(
            pd.Timestamp(config.dates.reporting_start),
            pd.Timestamp(config.dates.reporting_end) + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1),
        ).all()
    )
    snapshot_dates = pd.to_datetime(snapshots["snapshot_date"], errors="coerce")
    date_checks["snapshots_are_month_end"] = bool(
        snapshot_dates.notna().all() and snapshot_dates.dt.is_month_end.all()
    )
    date_checks["snapshots_not_after_reporting_end"] = bool(
        snapshot_dates.notna().all() and snapshot_dates.le(pd.Timestamp(config.dates.reporting_end)).all()
    )
    loan_origination = pd.to_datetime(loans["origination_date"], errors="coerce")
    loan_maturity = pd.to_datetime(loans["maturity_date"], errors="coerce")
    date_checks["loan_dates_ordered"] = bool(
        loan_origination.notna().all()
        and loan_maturity.notna().all()
        and loan_origination.le(loan_maturity).all()
        and loan_origination.between(
            pd.Timestamp(config.dates.loan_origination_start),
            pd.Timestamp(config.dates.loan_origination_end),
        ).all()
    )
    due_dates = pd.to_datetime(repayments["scheduled_due_date"], errors="coerce")
    paid_dates = pd.to_datetime(repayments["actual_payment_date"], errors="coerce")
    date_checks["repayment_dates_consistent"] = bool(
        due_dates.notna().all()
        and (paid_dates[repayments["amount_paid"].gt(0)].notna().all())
        and paid_dates[repayments["amount_paid"].gt(0)].ge(due_dates[repayments["amount_paid"].gt(0)]).all()
        and paid_dates[repayments["amount_paid"].gt(0)].le(
            pd.Timestamp(config.dates.reporting_end)
        ).all()
    )
    alert_dates = pd.to_datetime(alerts["alert_timestamp"], errors="coerce")
    date_checks["alerts_within_reporting_period"] = bool(
        alert_dates.notna().all()
        and alert_dates.between(
            pd.Timestamp(config.dates.reporting_start),
            pd.Timestamp(config.dates.reporting_end) + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1),
        ).all()
    )
    checks.append(
        _check(
            "date_consistency",
            all(date_checks.values()),
            "Dataset timestamps, loan dates, repayment dates, and month-end snapshots are consistent.",
            date_checks,
        )
    )

    snapshot_key_duplicate_count = int(snapshots.duplicated(["loan_id", "snapshot_date"]).sum())
    checks.append(
        _check(
            "snapshot_unique_by_loan_and_month",
            snapshot_key_duplicate_count == 0,
            "There is at most one month-end snapshot per loan.",
            {"duplicate_loan_month_rows": snapshot_key_duplicate_count},
        )
    )

    repaid_totals = repayments.groupby("loan_id", sort=False)["amount_paid"].sum()
    loan_repaid = loans.set_index("loan_id")["total_amount_repaid"]
    repayment_reconciliation = loan_repaid.sub(repaid_totals, fill_value=0).abs()
    repayments_reconcile = bool(repayment_reconciliation.le(0.011).all())

    due_months = repayments.assign(
        _month=_month_periods(repayments["scheduled_due_date"])
    ).groupby(["loan_id", "_month"], sort=False)["scheduled_amount"].sum()
    snapshot_months = snapshots.assign(_month=_month_periods(snapshots["snapshot_date"]))
    scheduled_expected = pd.MultiIndex.from_frame(snapshot_months[["loan_id", "_month"]]).map(due_months).fillna(0)
    scheduled_matches = np.isclose(
        snapshot_months["scheduled_payment"].to_numpy(dtype=float),
        np.asarray(scheduled_expected, dtype=float),
        rtol=0,
        atol=0.011,
    ).all()
    snapshot_paid_totals = snapshots.groupby("loan_id", sort=False)["actual_payment"].sum()
    repayment_paid_totals = repayments.groupby("loan_id", sort=False)["amount_paid"].sum()
    actual_matches = np.isclose(
        snapshot_paid_totals.reindex(repayment_paid_totals.index, fill_value=0).to_numpy(dtype=float),
        repayment_paid_totals.to_numpy(dtype=float),
        rtol=0,
        atol=0.021,
    ).all()

    ordered_snapshots = snapshots.assign(
        _snapshot_date=pd.to_datetime(snapshots["snapshot_date"], errors="coerce")
    ).sort_values(["loan_id", "_snapshot_date"], kind="stable")
    opening_expected = ordered_snapshots.groupby("loan_id", sort=False)["closing_balance"].shift()
    first_snapshot = opening_expected.isna()
    origination_balance = ordered_snapshots["loan_id"].map(loans.set_index("loan_id")["loan_amount"])
    balance_chain_ok = bool(
        np.isclose(
            ordered_snapshots.loc[first_snapshot, "opening_balance"].to_numpy(dtype=float),
            origination_balance.loc[first_snapshot].to_numpy(dtype=float),
            rtol=0,
            atol=0.011,
        ).all()
        and np.isclose(
            ordered_snapshots.loc[~first_snapshot, "opening_balance"].to_numpy(dtype=float),
            opening_expected.loc[~first_snapshot].to_numpy(dtype=float),
            rtol=0,
            atol=0.011,
        ).all()
        and ordered_snapshots["closing_balance"].ge(0).all()
        and ordered_snapshots["closing_balance"].le(ordered_snapshots["opening_balance"] + 0.011).all()
    )
    checks.append(
        _check(
            "loan_repayment_snapshot_reconciliation",
            repayments_reconcile and scheduled_matches and actual_matches and balance_chain_ok,
            "Loan totals, monthly scheduled payments, total actual payments, and snapshot balances reconcile.",
            {
                "loan_total_amount_repaid_matches_repayments": repayments_reconcile,
                "monthly_scheduled_payment_matches_repayments": bool(scheduled_matches),
                "total_snapshot_actual_payment_matches_repayments": bool(actual_matches),
                "snapshot_balance_chain_is_consistent": balance_chain_ok,
                "maximum_loan_repayment_difference_gbp": float(repayment_reconciliation.max()) if len(repayment_reconciliation) else 0.0,
            },
        )
    )

    sorted_history = snapshots.assign(
        _snapshot_date=pd.to_datetime(snapshots["snapshot_date"], errors="coerce")
    ).sort_values(["loan_id", "_snapshot_date"], kind="stable")
    expected_history_default = sorted_history.groupby("loan_id", sort=False)["days_past_due"].transform(
        lambda values: values.ge(90).cummax()
    )
    snapshot_default_ok = sorted_history["default_flag"].astype(bool).eq(expected_history_default).all()
    first_default_date = (
        snapshots.loc[snapshots["days_past_due"].ge(90)]
        .assign(_date=lambda frame: pd.to_datetime(frame["snapshot_date"], errors="coerce"))
        .groupby("loan_id", sort=False)["_date"]
        .min()
    )
    loan_default_dates = pd.to_datetime(loans.set_index("loan_id")["default_date"], errors="coerce")
    expected_loan_default = pd.Series(
        loan_default_dates.index.isin(first_default_date.index),
        index=loan_default_dates.index,
    )
    loan_default_flag = loans.set_index("loan_id")["default_flag"].astype(bool)
    loan_default_date_match = loan_default_dates.eq(first_default_date.reindex(loan_default_dates.index)) | (
        loan_default_dates.isna() & first_default_date.reindex(loan_default_dates.index).isna()
    )
    default_ok = bool(
        snapshot_default_ok
        and loan_default_flag.eq(expected_loan_default).all()
        and loan_default_date_match.all()
    )
    latest_snapshots = sorted_history.groupby("loan_id", sort=False).tail(1).set_index("loan_id")
    loan_indexed = loans.set_index("loan_id")
    latest_fields_ok = bool(
        loan_indexed["loan_status"].eq(latest_snapshots["loan_status"]).all()
        and np.isclose(loan_indexed["outstanding_balance"], latest_snapshots["closing_balance"], rtol=0, atol=0.011).all()
        and loan_indexed["days_past_due"].eq(latest_snapshots["days_past_due"]).all()
    )
    checks.append(
        _check(
            "default_derived_from_90_dpd_history",
            default_ok and latest_fields_ok,
            "Default flags and dates derive from snapshot history reaching 90 days past due, and current loan performance matches the latest snapshot.",
            {
                "snapshot_default_flags_follow_90_dpd": bool(snapshot_default_ok),
                "loan_default_flag_and_date_match_history": bool(default_ok),
                "latest_loan_performance_matches_snapshot": latest_fields_ok,
                "defaulted_loans": int(loan_default_flag.sum()),
            },
        )
    )

    scenario_counts = transactions["generation_scenario"].value_counts().to_dict()
    expected_scenario_counts = allocate_counts(
        len(transactions), config.transaction_generation.scenario_distribution
    )
    scenario_ok = scenario_counts == expected_scenario_counts
    checks.append(
        _check(
            "transaction_scenario_proportions",
            scenario_ok,
            "Normal and unusual transaction scenarios match the configured allocation.",
            {"actual": scenario_counts, "expected": expected_scenario_counts},
        )
    )

    matching_alerts = evaluate_monitoring_rules(transactions, rules, customers, config)
    actual_alert_counter = Counter(
        (
            str(row.transaction_id),
            str(row.rule_id),
            pd.Timestamp(row.alert_timestamp),
        )
        for row in alerts[["transaction_id", "rule_id", "alert_timestamp"]].itertuples(index=False)
    )
    expected_alert_counter = Counter(
        (
            str(row.transaction_id),
            str(row.rule_id),
            pd.Timestamp(row.alert_timestamp),
        )
        for row in matching_alerts[["transaction_id", "rule_id", "alert_timestamp"]].itertuples(index=False)
    )
    alert_matches_ok = actual_alert_counter == expected_alert_counter
    rules_by_id = rules.set_index("rule_id")
    alert_metadata_ok = bool(
        alerts["alert_category"].eq(alerts["rule_id"].map(rules_by_id["rule_category"])).all()
        and alerts["severity"].eq(alerts["rule_id"].map(rules_by_id["severity"])).all()
    )
    transaction_customer = transactions.set_index("transaction_id")["customer_id"]
    alert_customer_ok = alerts["customer_id"].eq(alerts["transaction_id"].map(transaction_customer)).all()
    checks.append(
        _check(
            "alerts_match_monitoring_rules",
            alert_matches_ok and alert_metadata_ok and alert_customer_ok,
            "Every alert matches the configured evaluator and agrees with its transaction and rule metadata.",
            {
                "actual_alerts": len(alerts),
                "evaluator_matches": len(matching_alerts),
                "rule_transaction_timestamp_pairs_match": bool(alert_matches_ok),
                "category_and_severity_match_rule": bool(alert_metadata_ok),
                "customer_matches_triggering_transaction": bool(alert_customer_ok),
            },
        )
    )

    expected_investigation_count = floor(
        len(alerts) * config.investigation_generation.investigation_rate + 0.5
    )
    expected_closed_count = floor(
        expected_investigation_count * config.investigation_generation.closed_share + 0.5
    )
    actual_closed = investigations["investigation_status"].eq("Closed")
    open_cases = ~actual_closed
    investigation_dates = {
        "assigned_on_or_after_alert": bool(
            pd.to_datetime(
                investigations["assigned_date"], errors="coerce"
            ).ge(pd.to_datetime(investigations["alert_id"].map(
                alerts.set_index("alert_id")["alert_timestamp"]
            ), errors="coerce").dt.normalize()).all()
        ),
        "start_on_or_after_assignment": bool(
            pd.to_datetime(investigations["investigation_start_date"], errors="coerce").ge(
                pd.to_datetime(investigations["assigned_date"], errors="coerce")
            ).all()
        ),
        "closed_on_or_after_start": bool(
            pd.to_datetime(investigations.loc[actual_closed, "investigation_closed_date"], errors="coerce").ge(
                pd.to_datetime(investigations.loc[actual_closed, "investigation_start_date"], errors="coerce")
            ).all()
        ),
        "open_cases_have_no_closure": bool(
            investigations.loc[open_cases, "investigation_closed_date"].isna().all()
            and investigations.loc[open_cases, "investigation_outcome"].isna().all()
        ),
        "closed_cases_have_closure_and_outcome": bool(
            investigations.loc[actual_closed, "investigation_closed_date"].notna().all()
            and investigations.loc[actual_closed, "investigation_outcome"].notna().all()
        ),
        "closure_duration_matches_dates": bool(
            (
                pd.to_datetime(investigations.loc[actual_closed, "investigation_closed_date"], errors="coerce")
                - pd.to_datetime(investigations.loc[actual_closed, "investigation_start_date"], errors="coerce")
            ).dt.days.eq(investigations.loc[actual_closed, "investigation_duration_days"]).all()
        ),
    }
    investigation_count_ok = len(investigations) == expected_investigation_count
    closed_count_ok = int(actual_closed.sum()) == expected_closed_count
    checks.append(
        _check(
            "investigation_selection_and_closure",
            investigation_count_ok and closed_count_ok and all(investigation_dates.values()),
            "Investigation counts, alert links, statuses, and closure dates follow configured workflow proportions.",
            {
                "actual_investigations": len(investigations),
                "expected_investigations": expected_investigation_count,
                "actual_closed": int(actual_closed.sum()),
                "expected_closed": expected_closed_count,
                "actual_open_or_in_progress": int(open_cases.sum()),
                "date_and_status_checks": investigation_dates,
            },
        )
    )

    invalid_raw_references = int(
        (~raw.transactions["customer_id"].isin(raw.customers["customer_id"])).sum()
    )
    raw_duplicates = int(raw.transactions["transaction_id"].duplicated().sum())
    raw_missing_employment = int(raw.customers["employment_status"].isna().sum())
    raw_missing_income = int(raw.customers["annual_income"].isna().sum())
    defects = config.data_quality
    expected_defects = {
        "missing_employment_status": _expected_defect_count(len(raw.customers), defects.missing_employment_rate),
        "missing_annual_income": _expected_defect_count(len(raw.customers), defects.missing_income_rate),
        "duplicate_transaction_ids": _expected_defect_count(len(data["transactions"]), defects.duplicate_transaction_rate),
        "invalid_transaction_customer_references": _expected_defect_count(len(data["transactions"]), defects.invalid_customer_reference_rate),
    }
    observed_defects = {
        "missing_employment_status": raw_missing_employment,
        "missing_annual_income": raw_missing_income,
        "duplicate_transaction_ids": raw_duplicates,
        "invalid_transaction_customer_references": invalid_raw_references,
    }
    curation_actions = {
        "missing_employment_status": result.missing_employment_values_retained,
        "missing_annual_income": result.missing_income_values_retained,
        "duplicate_transaction_ids": result.duplicate_transaction_rows_removed,
        "invalid_transaction_customer_references": result.invalid_customer_reference_rows_quarantined,
    }
    expected_actions = {
        "missing_employment_status": raw_missing_employment,
        "missing_annual_income": raw_missing_income,
        "duplicate_transaction_ids": raw_duplicates,
        "invalid_transaction_customer_references": invalid_raw_references,
    }
    defect_rows = []
    for defect_id in expected_defects:
        defect_rows.append(
            DefectObservation(
                defect_id=defect_id,
                configured_rate={
                    "missing_employment_status": defects.missing_employment_rate,
                    "missing_annual_income": defects.missing_income_rate,
                    "duplicate_transaction_ids": defects.duplicate_transaction_rate,
                    "invalid_transaction_customer_references": defects.invalid_customer_reference_rate,
                }[defect_id],
                expected_count=expected_defects[defect_id],
                detected_count=observed_defects[defect_id],
                detected=observed_defects[defect_id] == expected_defects[defect_id],
                curated_action_count=curation_actions[defect_id],
                curation_action={
                    "missing_employment_status": "retained as null; no employment value was guessed",
                    "missing_annual_income": "retained as null; no income value was guessed",
                    "duplicate_transaction_ids": "exact duplicate rows removed; conflicting copies are rejected",
                    "invalid_transaction_customer_references": "rows quarantined outside the eight core datasets",
                }[defect_id],
            )
        )
    quality_ok = all(
        item.detected and item.curated_action_count == expected_actions[item.defect_id]
        for item in defect_rows
    )
    checks.append(
        _check(
            "raw_defects_detected_and_handled",
            quality_ok,
            "All four configured raw defects are detected and their curation actions are accounted for.",
            {"defects": [item.model_dump(mode="json") for item in defect_rows]},
        )
    )

    return ValidationReport(
        overall_status="failed" if any(check.status == "failed" for check in checks) else "passed",
        checks=checks,
    )


def build_data_quality_report(
    result: CurationResult,
    config: GenerationConfig,
    validation: ValidationReport | None = None,
) -> DataQualityReport:
    """Summarize defect detection and conservative curation actions."""
    report = validation or validate_curated_datasets(result, config)
    defect_check = next(check for check in report.checks if check.check_id == "raw_defects_detected_and_handled")
    defects = [DefectObservation.model_validate(item) for item in defect_check.details["defects"]]
    return DataQualityReport(
        overall_status="passed" if defect_check.status == "passed" else "failed",
        defects=defects,
        retained_known_missing_values={
            "employment_status": result.missing_employment_values_retained,
            "annual_income": result.missing_income_values_retained,
        },
    )


def build_generation_summary(
    result: CurationResult,
    config: GenerationConfig,
    output_root: str,
) -> GenerationSummary:
    """Report observed raw and curated counts without altering target rows."""
    return GenerationSummary(
        random_seed=config.project.random_seed,
        reporting_start=config.dates.reporting_start,
        reporting_end=config.dates.reporting_end,
        row_counts={
            "raw": {name: len(frame) for name, frame in result.raw_datasets.as_ordered_dict().items()},
            "curated": {name: len(frame) for name, frame in result.curated_datasets.as_ordered_dict().items()},
            "quarantined": {"transactions_invalid_customer_reference": len(result.quarantined_transactions)},
        },
        output_directories={
            "raw": str(Path(output_root) / "raw"),
            "curated": str(Path(output_root) / "processed"),
            "rejected": str(Path(output_root) / "rejected"),
        },
    )
