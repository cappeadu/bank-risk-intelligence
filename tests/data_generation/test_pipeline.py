from pathlib import Path

import pandas as pd
import yaml

from bank_risk_data.config import GenerationConfig
from bank_risk_data.pipeline import DATASET_ORDER, generate_all_datasets


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "config" / "generation_config.yaml"


def _small_config() -> GenerationConfig:
    raw_config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    raw_config["record_targets"].update(
        customers=200,
        loans=400,
        transactions=10_000,
    )
    return GenerationConfig.model_validate(raw_config)


def test_pipeline_generates_linked_datasets_in_required_order_and_repeats():
    config = _small_config()

    first_run = generate_all_datasets(config)
    second_run = generate_all_datasets(config)
    first_datasets = first_run.as_ordered_dict()
    second_datasets = second_run.as_ordered_dict()

    assert tuple(first_datasets) == DATASET_ORDER
    assert tuple(second_datasets) == DATASET_ORDER
    assert len(first_run.customers) == config.record_targets.customers
    assert len(first_run.loans) == config.record_targets.loans
    assert len(first_run.transactions) == config.record_targets.transactions
    assert len(first_run.monitoring_rules) == config.record_targets.monitoring_rules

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
    for name, key in primary_keys.items():
        assert first_datasets[name][key].notna().all()
        assert first_datasets[name][key].is_unique

    customer_ids = set(first_run.customers["customer_id"])
    loan_ids = set(first_run.loans["loan_id"])
    transaction_ids = set(first_run.transactions["transaction_id"])
    rule_ids = set(first_run.monitoring_rules["rule_id"])
    alert_ids = set(first_run.alerts["alert_id"])

    assert first_run.loans["customer_id"].isin(customer_ids).all()
    assert first_run.repayments["loan_id"].isin(loan_ids).all()
    assert first_run.loan_monthly_snapshots["loan_id"].isin(loan_ids).all()
    assert first_run.transactions["customer_id"].isin(customer_ids).all()
    assert first_run.alerts["transaction_id"].isin(transaction_ids).all()
    assert first_run.alerts["rule_id"].isin(rule_ids).all()
    assert first_run.investigations["alert_id"].isin(alert_ids).all()
    assert first_run.investigations["alert_id"].is_unique
    assert not first_run.loan_monthly_snapshots.duplicated(
        ["loan_id", "snapshot_date"]
    ).any()

    for name in DATASET_ORDER:
        pd.testing.assert_frame_equal(first_datasets[name], second_datasets[name])
