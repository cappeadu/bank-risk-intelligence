import numpy as np
import pandas as pd
import pytest

from bank_risk_data.config import load_generation_config
from bank_risk_data.generators.common import allocate_counts
from bank_risk_data.generators.customers import generate_customers
from bank_risk_data.generators.transaction_stage import generate_transaction_monitoring
from bank_risk_data.generators.transactions import (
    MONITORING_RULE_COLUMNS,
    TRANSACTION_COLUMNS,
    generate_monitoring_rules,
    generate_transactions,
)


@pytest.fixture(scope="module")
def generated_stage():
    config = load_generation_config("config/generation_config.yaml")
    rng = np.random.default_rng(config.project.random_seed)
    customers = generate_customers(config, rng)
    stage = generate_transaction_monitoring(customers, config, rng)
    return config, customers, stage


def test_transaction_and_rule_schemas_counts_and_keys(generated_stage):
    config, customers, stage = generated_stage
    transactions = stage.transactions
    rules = stage.monitoring_rules

    assert len(transactions) == config.record_targets.transactions == 200_000
    assert transactions.columns.tolist() == TRANSACTION_COLUMNS
    assert transactions["transaction_id"].is_unique
    assert transactions["transaction_id"].notna().all()
    assert transactions["customer_id"].isin(customers["customer_id"]).all()
    account_by_customer = customers.set_index("customer_id")["primary_account_id"]
    assert transactions["account_id"].equals(
        transactions["customer_id"].map(account_by_customer).rename("account_id")
    )

    assert len(rules) == config.record_targets.monitoring_rules == 15
    assert rules.columns.tolist() == MONITORING_RULE_COLUMNS
    assert rules["rule_id"].is_unique
    assert rules["rule_id"].tolist() == [f"RULE{index:03d}" for index in range(1, 16)]


def test_transaction_values_dates_and_scenario_counts(generated_stage):
    config, customers, stage = generated_stage
    transactions = stage.transactions
    timestamps = pd.to_datetime(transactions["transaction_timestamp"])
    start = pd.Timestamp(config.dates.reporting_start)
    end = pd.Timestamp(config.dates.reporting_end) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)

    assert timestamps.between(start, end).all()
    assert transactions["amount"].gt(0).all()
    assert transactions["currency"].eq("GBP").all()
    assert transactions["transaction_direction"].isin({"Credit", "Debit"}).all()
    assert transactions["transaction_status"].isin({"Completed", "Declined", "Reversed"}).all()
    assert set(transactions["customer_id"]).issubset(set(customers["customer_id"]))
    assert transactions.groupby("counterparty_id")["counterparty_country"].nunique().le(1).all()
    assert transactions.groupby("counterparty_id")["counterparty_type"].nunique().le(1).all()
    normal = transactions.loc[
        transactions["generation_scenario"] == "normal_activity", "counterparty_id"
    ]
    assert 1 - normal.nunique() / len(normal) > 0.5
    assert transactions.loc[
        transactions["transaction_type"] != "Card payment", "merchant_category"
    ].isna().all()

    expected = allocate_counts(
        config.record_targets.transactions,
        config.transaction_generation.scenario_distribution,
    )
    assert transactions["generation_scenario"].value_counts().to_dict() == expected


def test_unusual_scenarios_are_grouped_and_match_their_generation_rules(generated_stage):
    config, customers, stage = generated_stage
    transactions = stage.transactions
    settings = config.transaction_generation
    rule_thresholds = stage.monitoring_rules.set_index("rule_id")["threshold_value"]

    high_value = transactions.loc[
        transactions["generation_scenario"] == "high_value_transfer"
    ]
    assert high_value["transaction_type"].eq("Transfer").all()
    assert high_value["transaction_direction"].eq("Debit").all()
    assert high_value["amount"].ge(
        rule_thresholds["RULE001"] * settings.high_value_transfer_multiplier
    ).all()

    rapid = transactions.loc[transactions["generation_scenario"] == "rapid_movement"]
    rapid_groups = rapid.groupby("customer_id")
    assert rapid_groups.size().eq(settings.rapid_sequence_size).all()
    assert rapid["transaction_type"].eq("Transfer").all()
    assert rapid_groups["transaction_direction"].nunique().eq(1).all()
    assert rapid_groups["transaction_direction"].first().value_counts().to_dict() == {
        "Debit": len(rapid_groups) // 2,
        "Credit": len(rapid_groups) // 2,
    }
    assert (
        rapid_groups["transaction_timestamp"].max()
        - rapid_groups["transaction_timestamp"].min()
    ).le(pd.Timedelta(minutes=settings.rapid_sequence_window_minutes)).all()

    cash = transactions.loc[transactions["generation_scenario"] == "cash_intensive"]
    cash_groups = cash.groupby("customer_id")
    assert cash_groups.size().eq(settings.cash_sequence_size).all()
    assert cash_groups["transaction_type"].apply(
        lambda values: values.eq("Cash deposit").sum()
    ).eq(settings.cash_deposit_count_per_sequence).all()
    cash_deposits = cash.loc[cash["transaction_type"] == "Cash deposit"]
    cash_withdrawals = cash.loc[cash["transaction_type"] == "Cash withdrawal"]
    assert cash_deposits["amount"].ge(rule_thresholds["RULE002"]).all()
    assert cash_withdrawals["amount"].ge(rule_thresholds["RULE003"]).all()

    structuring = transactions.loc[
        transactions["generation_scenario"] == "structuring_pattern"
    ]
    structuring_groups = structuring.groupby("customer_id")
    assert structuring_groups.size().eq(settings.structuring_sequence_size).all()
    assert structuring["transaction_type"].eq("Cash deposit").all()
    assert structuring["amount"].lt(settings.structuring_transaction_cap_gbp).all()
    assert structuring_groups["amount"].sum().ge(
        settings.structuring_aggregate_min_gbp
    ).all()

    geography = transactions.loc[
        transactions["generation_scenario"] == "geographic_change"
    ]
    assert geography["counterparty_country"].eq(
        settings.geographic_change_country_code
    ).all()

    dormant = transactions.loc[
        transactions["generation_scenario"] == "dormant_account_activity"
    ]
    assert dormant.groupby("customer_id").size().eq(settings.dormant_sequence_size).all()
    customer_status = customers.set_index("customer_id")["customer_status"]
    assert dormant["customer_id"].map(customer_status).eq("Dormant").all()
    for customer_id, scenario_rows in dormant.groupby("customer_id"):
        all_rows = transactions.loc[transactions["customer_id"] == customer_id].sort_values(
            "transaction_timestamp"
        )
        prior_rows = all_rows.loc[all_rows["generation_scenario"] == "normal_activity"]
        scenario_dates = pd.to_datetime(scenario_rows["transaction_timestamp"]).sort_values()
        assert not prior_rows.empty
        assert (
            scenario_dates.iloc[0] - pd.to_datetime(prior_rows["transaction_timestamp"]).max()
        ) > pd.Timedelta(days=settings.dormant_inactivity_days)
        assert scenario_dates.diff().dropna().gt(
            pd.Timedelta(days=settings.dormant_inactivity_days)
        ).all()


def test_monitoring_rules_copy_configured_definitions(generated_stage):
    config, _, stage = generated_stage
    rules = stage.monitoring_rules

    for configured, row in zip(config.monitoring_rules, rules.to_dict("records")):
        assert row == configured.model_dump()
    assert rules["active_flag"].all()
    assert rules["effective_from"].eq(config.dates.reporting_start).all()


def test_transaction_generation_is_reproducible(generated_stage):
    config, customers, first_stage = generated_stage
    repeated = generate_transactions(
        customers,
        config,
        np.random.default_rng(config.project.random_seed + 1),
    )
    second = generate_transactions(
        customers,
        config,
        np.random.default_rng(config.project.random_seed + 1),
    )
    pd.testing.assert_frame_equal(repeated, second)
    assert first_stage.transactions["transaction_id"].is_unique


def test_transaction_generation_rejects_broken_customer_keys(generated_stage):
    config, customers, _ = generated_stage
    invalid_customers = customers.copy()
    invalid_customers.loc[1, "customer_id"] = invalid_customers.loc[0, "customer_id"]

    with pytest.raises(ValueError, match="customer_id values must be present and unique"):
        generate_transactions(
            invalid_customers,
            config,
            np.random.default_rng(config.project.random_seed),
        )


def test_rule_generator_is_deterministic():
    config = load_generation_config("config/generation_config.yaml")

    pd.testing.assert_frame_equal(
        generate_monitoring_rules(config), generate_monitoring_rules(config)
    )
