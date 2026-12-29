import numpy as np
import pandas as pd
import pytest

from bank_risk_data.config import load_generation_config
from bank_risk_data.generators.alert_investigation_stage import generate_alerts_and_investigations
from bank_risk_data.generators.customers import generate_customers
from bank_risk_data.generators.investigations import generate_investigations
from bank_risk_data.generators.transaction_stage import generate_transaction_monitoring
from bank_risk_data.generators.alerts import (
    ALERT_COLUMNS,
    _window_counts,
    _window_crossings,
    evaluate_monitoring_rules,
)
from bank_risk_data.generators.investigations import INVESTIGATION_COLUMNS


@pytest.fixture(scope="module")
def generated_alert_stage():
    config = load_generation_config("config/generation_config.yaml")
    rng = np.random.default_rng(config.project.random_seed)
    customers = generate_customers(config, rng)
    transaction_stage = generate_transaction_monitoring(customers, config, rng)
    stage = generate_alerts_and_investigations(
        transaction_stage.transactions,
        transaction_stage.monitoring_rules,
        customers,
        config,
        rng,
    )
    return config, customers, transaction_stage, stage


def test_alerts_have_expected_schema_and_actual_rule_links(generated_alert_stage):
    config, customers, transaction_stage, stage = generated_alert_stage
    alerts = stage.alerts
    transactions = transaction_stage.transactions.set_index("transaction_id")

    assert alerts.columns.tolist() == ALERT_COLUMNS
    assert alerts["alert_id"].notna().all()
    assert alerts["alert_id"].is_unique
    assert alerts["transaction_id"].isin(transactions.index).all()
    assert alerts["customer_id"].isin(customers["customer_id"]).all()
    assert alerts["rule_id"].isin(transaction_stage.monitoring_rules["rule_id"]).all()
    assert alerts["alert_timestamp"].eq(
        alerts["transaction_id"].map(transactions["transaction_timestamp"])
    ).all()
    assert alerts["priority_score"].between(0, 100).all()
    assert alerts["alert_status"].eq("New").all()

    # Verify the principal single-transaction rule against source transaction data.
    high_value = alerts.loc[alerts["rule_id"] == "RULE001"]
    triggered = transactions.loc[high_value["transaction_id"]]
    assert triggered["transaction_type"].eq("Transfer").all()
    assert triggered["transaction_direction"].eq("Debit").all()
    threshold = transaction_stage.monitoring_rules.set_index("rule_id").loc[
        "RULE001", "threshold_value"
    ]
    assert triggered["amount"].ge(threshold).all()

    # With seed 42, this is the full rule-evaluation result, not a count quota.
    assert len(alerts) == 14_270
    assert not alerts.duplicated(["transaction_id", "rule_id"]).any()


def test_generation_scenario_is_not_used_as_a_rule_input(generated_alert_stage):
    config, customers, transaction_stage, stage = generated_alert_stage
    matching_id = stage.alerts.loc[stage.alerts["rule_id"] == "RULE001", "transaction_id"].iloc[0]
    no_scenario_metadata = transaction_stage.transactions.loc[
        transaction_stage.transactions["transaction_id"] == matching_id
    ].drop(columns="generation_scenario")
    customer_id = no_scenario_metadata["customer_id"].iloc[0]
    one_customer = customers.loc[customers["customer_id"] == customer_id]
    repeated = evaluate_monitoring_rules(
        no_scenario_metadata,
        transaction_stage.monitoring_rules,
        one_customer,
        config,
    )
    assert repeated["rule_id"].eq("RULE001").any()


def test_window_crossing_emits_first_qualifying_transaction_per_incident():
    rows = pd.DataFrame(
        {
            "customer_id": ["A", "A", "A", "A", "B", "B"],
            "transaction_timestamp": pd.to_datetime(
                [
                    "2024-01-01 00:00",
                    "2024-01-01 00:30",
                    "2024-01-01 02:00",
                    "2024-01-01 02:30",
                    "2024-01-01 00:00",
                    "2024-01-01 00:30",
                ]
            ),
            "transaction_id": ["T1", "T2", "T3", "T4", "T5", "T6"],
        },
    )
    result = _window_crossings(
        rows,
        1,
        lambda group, starts: _window_counts(len(group), starts) >= 2,
    )
    assert [row["transaction_id"] for row in result] == ["T2", "T4", "T6"]


def test_investigations_have_target_counts_and_reconcile_to_alerts(generated_alert_stage):
    config, _, _, stage = generated_alert_stage
    investigations = stage.investigations
    settings = config.investigation_generation

    assert investigations.columns.tolist() == INVESTIGATION_COLUMNS
    expected_total = int(
        np.floor(
            len(stage.alerts) * config.investigation_generation.investigation_rate + 0.5
        )
    )
    expected_closed = int(
        np.floor(
            expected_total * config.investigation_generation.closed_share + 0.5
        )
    )
    expected_open = expected_total - expected_closed
    assert len(investigations) == expected_total
    assert investigations["investigation_id"].is_unique
    assert investigations["alert_id"].is_unique
    assert investigations["alert_id"].isin(stage.alerts["alert_id"]).all()
    assert investigations["investigation_status"].eq("Closed").sum() == expected_closed
    assert investigations["investigation_status"].ne("Closed").sum() == expected_open

    closed = investigations["investigation_status"].eq("Closed")
    assert investigations.loc[closed, "investigation_closed_date"].notna().all()
    assert investigations.loc[closed, "investigation_outcome"].notna().all()
    assert investigations.loc[closed, "investigation_duration_days"].notna().all()
    assert investigations.loc[~closed, "investigation_closed_date"].isna().all()
    assert investigations.loc[~closed, "investigation_outcome"].isna().all()
    assert investigations.loc[~closed, "investigation_duration_days"].isna().all()
    assert (
        investigations["investigation_start_date"] >= investigations["assigned_date"]
    ).all()
    assert (
        investigations.loc[closed, "investigation_closed_date"]
        >= investigations.loc[closed, "investigation_start_date"]
    ).all()


def test_investigation_selection_is_reproducible(generated_alert_stage):
    config, _, transaction_stage, stage = generated_alert_stage
    repeated = generate_investigations(
        stage.alerts,
        transaction_stage.transactions,
        config,
        np.random.default_rng(1234),
    )
    repeated_seed = generate_investigations(
        stage.alerts,
        transaction_stage.transactions,
        config,
        np.random.default_rng(1234),
    )
    pd.testing.assert_frame_equal(repeated, repeated_seed)

