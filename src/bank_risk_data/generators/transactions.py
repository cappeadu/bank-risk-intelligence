"""Generate synthetic transaction histories and the monitoring-rule catalogue."""

from datetime import date

import numpy as np
import pandas as pd

from bank_risk_data.config import GenerationConfig, MonitoringRuleSetting
from bank_risk_data.generators.common import allocate_counts, sample_categories

TRANSACTION_COLUMNS = [
    "transaction_id",
    "customer_id",
    "account_id",
    "transaction_timestamp",
    "transaction_type",
    "transaction_direction",
    "amount",
    "currency",
    "channel",
    "counterparty_id",
    "counterparty_type",
    "counterparty_country",
    "merchant_category",
    "transaction_status",
    "generation_scenario",
]

MONITORING_RULE_COLUMNS = [
    "rule_id",
    "rule_name",
    "rule_category",
    "rule_description",
    "threshold_value",
    "threshold_unit",
    "lookback_period_hours",
    "severity",
    "active_flag",
    "effective_from",
    "effective_to",
]

_MERCHANT_CATEGORIES = [
    "Groceries",
    "Fuel",
    "Travel",
    "Utilities",
    "Dining",
    "Retail",
    "Healthcare",
    "Entertainment",
]


def _choose_unique_customers(
    customers: pd.DataFrame,
    eligible_indices: np.ndarray,
    count: int,
    rng: np.random.Generator,
) -> np.ndarray:
    if count > len(eligible_indices):
        raise ValueError(
            f"transaction scenarios need {count} distinct customers, "
            f"but only {len(eligible_indices)} are available"
        )
    incomes = customers.iloc[eligible_indices]["annual_income"].to_numpy(dtype=float)
    weights = np.sqrt(np.maximum(incomes, 1_000) / 35_000)
    weights /= weights.sum()
    return rng.choice(eligible_indices, size=count, replace=False, p=weights)


def _sample_timestamps(
    count: int,
    start: pd.Timestamp,
    end: pd.Timestamp,
    rng: np.random.Generator,
) -> pd.DatetimeIndex:
    """Sample timestamps uniformly over the inclusive reporting period."""
    seconds = int((end - start).total_seconds())
    offsets = rng.integers(0, seconds + 1, size=count, dtype=np.int64)
    return pd.DatetimeIndex(start + pd.to_timedelta(offsets, unit="s"))


def _sequence_timestamps(
    group_count: int,
    sequence_size: int,
    window_seconds: int,
    start: pd.Timestamp,
    end: pd.Timestamp,
    rng: np.random.Generator,
) -> pd.DatetimeIndex:
    latest_start = end - pd.Timedelta(seconds=window_seconds)
    if latest_start < start:
        raise ValueError("transaction reporting period is shorter than a scenario window")
    bases = _sample_timestamps(group_count, start, latest_start, rng)
    offsets = np.linspace(0, window_seconds - 1, sequence_size, dtype=np.int64)
    return pd.DatetimeIndex(
        [base + pd.Timedelta(seconds=int(offset)) for base in bases for offset in offsets]
    )


def _make_batch(
    customers: pd.DataFrame,
    customer_indices: np.ndarray,
    timestamps: pd.DatetimeIndex,
    transaction_types: list[str],
    directions: list[str],
    amounts: np.ndarray,
    scenarios: list[str],
    config: GenerationConfig,
    rng: np.random.Generator,
    counterparty_countries: np.ndarray,
    counterparty_types: np.ndarray,
    preferred_counterparty_indices: np.ndarray,
    forced_country: str | None = None,
    completed_only: bool = False,
) -> pd.DataFrame:
    count = len(customer_indices)
    if not (
        len(timestamps)
        == len(transaction_types)
        == len(directions)
        == len(amounts)
        == len(scenarios)
        == count
    ):
        raise ValueError("transaction batch inputs must have matching lengths")

    registry_size = len(counterparty_countries)
    if forced_country is None:
        counterparty_indices = rng.integers(0, registry_size, size=count)
        use_preferred = rng.random(count) < config.transaction_generation.preferred_counterparty_share
        customer_preferences = preferred_counterparty_indices[customer_indices]
        preference_positions = rng.integers(
            0,
            config.transaction_generation.preferred_counterparty_count,
            size=count,
        )
        preferred_for_row = customer_preferences[
            np.arange(count), preference_positions
        ]
        counterparty_indices = np.where(
            use_preferred, preferred_for_row, counterparty_indices
        )
    else:
        country_indices = np.flatnonzero(counterparty_countries == forced_country)
        if len(country_indices) == 0:
            raise ValueError(f"no synthetic counterparty is configured for country {forced_country}")
        counterparty_indices = rng.choice(country_indices, size=count, replace=True)

    channels = [
        str(value)
        for value in sample_categories(
            count, config.transaction_generation.channel_distribution, rng
        )
    ]
    if completed_only:
        statuses = ["Completed"] * count
    else:
        statuses = [
            str(value)
            for value in sample_categories(
                count, config.transaction_generation.transaction_status_distribution, rng
            )
        ]
    merchant_categories = rng.choice(_MERCHANT_CATEGORIES, size=count).tolist()
    merchant_categories = [
        category if transaction_type == "Card payment" else None
        for transaction_type, category in zip(transaction_types, merchant_categories)
    ]

    customer_ids = customers["customer_id"].to_numpy()[customer_indices]
    account_ids = customers["primary_account_id"].to_numpy()[customer_indices]
    return pd.DataFrame(
        {
            "customer_id": customer_ids,
            "account_id": account_ids,
            "transaction_timestamp": timestamps,
            "transaction_type": transaction_types,
            "transaction_direction": directions,
            "amount": np.round(amounts.astype(float), 2),
            "currency": config.project.currency,
            "channel": channels,
            "counterparty_id": [f"CPY{index + 1:06d}" for index in counterparty_indices],
            "counterparty_type": counterparty_types[counterparty_indices],
            "counterparty_country": counterparty_countries[counterparty_indices],
            "merchant_category": merchant_categories,
            "transaction_status": statuses,
            "generation_scenario": scenarios,
        }
    )


def _normal_amounts(
    customers: pd.DataFrame,
    customer_indices: np.ndarray,
    config: GenerationConfig,
    rng: np.random.Generator,
) -> np.ndarray:
    settings = config.transaction_generation
    medians = _baseline_amount_medians(customers, customer_indices, config)
    amounts = rng.lognormal(
        mean=np.log(medians),
        sigma=settings.transaction_amount_lognormal_sigma,
    )
    return np.clip(amounts, 1.0, 25_000.0)


def _baseline_amount_medians(
    customers: pd.DataFrame,
    customer_indices: np.ndarray,
    config: GenerationConfig,
) -> np.ndarray:
    settings = config.transaction_generation
    incomes = customers["annual_income"].to_numpy(dtype=float)[customer_indices]
    income_factor = np.sqrt(np.maximum(incomes, 1_000) / 35_000)
    return settings.transaction_amount_median_gbp * (
        1 + settings.income_amount_weight * income_factor
    )


def _normal_transaction_batch(
    count: int,
    customers: pd.DataFrame,
    eligible_indices: np.ndarray,
    start: pd.Timestamp,
    end: pd.Timestamp,
    config: GenerationConfig,
    rng: np.random.Generator,
    counterparty_countries: np.ndarray,
    counterparty_types: np.ndarray,
    preferred_counterparty_indices: np.ndarray,
) -> pd.DataFrame:
    incomes = customers.iloc[eligible_indices]["annual_income"].to_numpy(dtype=float)
    weights = np.sqrt(np.maximum(incomes, 1_000) / 35_000)
    status = customers.iloc[eligible_indices]["customer_status"].to_numpy()
    weights *= np.where(status == "Active", 1.0, np.where(status == "Dormant", 0.35, 0.15))
    weights /= weights.sum()
    customer_indices = rng.choice(eligible_indices, size=count, replace=True, p=weights)
    settings = config.transaction_generation
    transaction_types = [
        str(value)
        for value in sample_categories(count, settings.transaction_type_distribution, rng)
    ]
    directions: list[str] = []
    for transaction_type in transaction_types:
        if transaction_type == "Cash deposit":
            directions.append("Credit")
        elif transaction_type in {"Cash withdrawal", "Card payment", "Direct debit"}:
            directions.append("Debit")
        else:
            directions.append(str(rng.choice(["Credit", "Debit"])))
    return _make_batch(
        customers=customers,
        customer_indices=customer_indices,
        timestamps=_sample_timestamps(count, start, end, rng),
        transaction_types=transaction_types,
        directions=directions,
        amounts=_normal_amounts(customers, customer_indices, config, rng),
        scenarios=["normal_activity"] * count,
        config=config,
        rng=rng,
        counterparty_countries=counterparty_countries,
        counterparty_types=counterparty_types,
        preferred_counterparty_indices=preferred_counterparty_indices,
    )


def _rule(config: GenerationConfig, rule_id: str) -> MonitoringRuleSetting:
    for rule in config.monitoring_rules:
        if rule.rule_id == rule_id:
            return rule
    raise ValueError(f"required monitoring rule {rule_id} is not configured")


def generate_transactions(
    customers: pd.DataFrame,
    config: GenerationConfig,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Generate the exact transaction target with controlled scenario sequences.

    Scenario metadata is synthetic evaluation metadata. It is retained in the
    dataset so later monitoring tests can measure detection, not as a fraud label.
    """
    required = {"customer_id", "primary_account_id", "annual_income", "customer_status"}
    missing = required - set(customers.columns)
    if missing:
        raise ValueError(f"customers is missing required columns: {sorted(missing)}")
    if len(customers) != config.record_targets.customers:
        raise ValueError(
            f"expected {config.record_targets.customers} customers, received {len(customers)}"
        )
    if customers["customer_id"].isna().any() or customers["customer_id"].duplicated().any():
        raise ValueError("customer_id values must be present and unique")
    if customers["primary_account_id"].isna().any():
        raise ValueError("primary_account_id values must be present")
    if customers["annual_income"].isna().any() or (customers["annual_income"] < 0).any():
        raise ValueError("customer annual_income must be present and non-negative")

    settings = config.transaction_generation
    total = config.record_targets.transactions
    scenario_counts = allocate_counts(total, settings.scenario_distribution)
    for scenario, sequence_size in (
        ("rapid_movement", settings.rapid_sequence_size),
        ("cash_intensive", settings.cash_sequence_size),
        ("structuring_pattern", settings.structuring_sequence_size),
        ("dormant_account_activity", settings.dormant_sequence_size),
    ):
        if scenario_counts[scenario] % sequence_size:
            raise ValueError(
                f"configured {scenario} count must be divisible by its sequence size"
            )

    start = pd.Timestamp(config.dates.reporting_start)
    end = pd.Timestamp(config.dates.reporting_end) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
    if start > end:
        raise ValueError("transaction reporting dates are invalid")

    country_counts = allocate_counts(
        settings.counterparty_registry_size,
        settings.counterparty_country_distribution,
    )
    country_registry = np.asarray(
        [country for country, count in country_counts.items() for _ in range(count)],
        dtype=object,
    )
    if settings.geographic_change_country_code not in country_registry:
        raise ValueError("counterparty registry does not contain the configured geographic-change country")
    rng.shuffle(country_registry)
    counterparty_types = rng.choice(
        ["Individual", "Business", "Other"],
        size=settings.counterparty_registry_size,
        p=[0.60, 0.35, 0.05],
    )
    preferred_counterparty_indices = np.vstack(
        [
            rng.choice(
                settings.counterparty_registry_size,
                size=settings.preferred_counterparty_count,
                replace=False,
            )
            for _ in range(len(customers))
        ]
    )

    customer_status = customers["customer_status"].to_numpy()
    dormant_pool = np.flatnonzero(customer_status == "Dormant")
    dormant_group_count = scenario_counts["dormant_account_activity"] // settings.dormant_sequence_size
    dormant_customers = _choose_unique_customers(customers, dormant_pool, dormant_group_count, rng)
    non_dormant_pool = np.flatnonzero(customer_status != "Dormant")

    rapid_group_count = scenario_counts["rapid_movement"] // settings.rapid_sequence_size
    cash_group_count = scenario_counts["cash_intensive"] // settings.cash_sequence_size
    structuring_group_count = scenario_counts["structuring_pattern"] // settings.structuring_sequence_size
    unique_special_count = (
        scenario_counts["high_value_transfer"]
        + rapid_group_count
        + cash_group_count
        + scenario_counts["geographic_change"]
        + structuring_group_count
    )
    if unique_special_count > len(non_dormant_pool):
        raise ValueError("configured unusual scenarios need more non-dormant customers than are available")
    special_customers = _choose_unique_customers(
        customers, non_dormant_pool, unique_special_count, rng
    )
    cursor = 0

    def take(count: int) -> np.ndarray:
        nonlocal cursor
        selected = special_customers[cursor : cursor + count]
        cursor += count
        return selected

    high_value_customers = take(scenario_counts["high_value_transfer"])
    rapid_customers = take(rapid_group_count)
    cash_customers = take(cash_group_count)
    geography_customers = take(scenario_counts["geographic_change"])
    structuring_customers = take(structuring_group_count)

    normal_count = scenario_counts["normal_activity"]
    setup_count = dormant_group_count
    batches = [
        _normal_transaction_batch(
            normal_count - setup_count,
            customers,
            non_dormant_pool,
            start,
            end,
            config,
            rng,
            country_registry,
            counterparty_types,
            preferred_counterparty_indices,
        )
    ]

    # Give each dormant-account scenario an earlier transaction, then leave the
    # configured inactivity gap before its generated reactivation sequence.
    if dormant_group_count:
        earliest_reactivation = start + pd.Timedelta(days=settings.dormant_inactivity_days + 1)
        latest_first_reactivation = end - pd.Timedelta(
            days=(settings.dormant_inactivity_days + 1)
            * (settings.dormant_sequence_size - 1)
        )
        if earliest_reactivation > latest_first_reactivation:
            raise ValueError("reporting period is too short for the dormant-account sequence")
        first_dates = _sample_timestamps(
            dormant_group_count, earliest_reactivation, latest_first_reactivation, rng
        )
        setup_dates = pd.DatetimeIndex(
            [start + pd.Timedelta(hours=12) for _ in range(dormant_group_count)]
        )
        setup_types = ["Card payment"] * dormant_group_count
        setup_directions = ["Debit"] * dormant_group_count
        batches.append(
            _make_batch(
                customers,
                dormant_customers,
                setup_dates,
                setup_types,
                setup_directions,
                rng.uniform(10, 120, size=dormant_group_count),
                ["normal_activity"] * dormant_group_count,
                config,
                rng,
                country_registry,
                counterparty_types,
                preferred_counterparty_indices,
                completed_only=True,
            )
        )
        dormant_dates = pd.DatetimeIndex(
            [
                first_dates[group]
                + pd.Timedelta(
                    days=sequence_index * (settings.dormant_inactivity_days + 1)
                )
                for group in range(dormant_group_count)
                for sequence_index in range(settings.dormant_sequence_size)
            ]
        )
        dormant_types = ["Transfer"] * scenario_counts["dormant_account_activity"]
        batches.append(
            _make_batch(
                customers,
                np.repeat(dormant_customers, settings.dormant_sequence_size),
                dormant_dates,
                dormant_types,
                ["Debit"] * len(dormant_types),
                rng.uniform(500, 1_500, size=len(dormant_types)),
                ["dormant_account_activity"] * len(dormant_types),
                config,
                rng,
                country_registry,
                counterparty_types,
                preferred_counterparty_indices,
                completed_only=True,
            )
        )

    high_value_count = scenario_counts["high_value_transfer"]
    high_value_threshold = _rule(config, "RULE001").threshold_value
    unusual_size_multiplier = _rule(config, "RULE010").threshold_value
    high_value_floor = np.maximum(
        high_value_threshold * settings.high_value_transfer_multiplier,
        _baseline_amount_medians(customers, high_value_customers, config)
        * unusual_size_multiplier,
    )
    batches.append(
        _make_batch(
            customers,
            high_value_customers,
            _sample_timestamps(high_value_count, start, end, rng),
            ["Transfer"] * high_value_count,
            ["Debit"] * high_value_count,
            high_value_floor * rng.uniform(1.0, 1.5, size=high_value_count),
            ["high_value_transfer"] * high_value_count,
            config,
            rng,
            country_registry,
            counterparty_types,
            preferred_counterparty_indices,
            completed_only=True,
        )
    )

    rapid_count = scenario_counts["rapid_movement"]
    rapid_dates = _sequence_timestamps(
        rapid_group_count,
        settings.rapid_sequence_size,
        settings.rapid_sequence_window_minutes * 60,
        start,
        end,
        rng,
    )
    outgoing_groups = int(round(rapid_group_count * settings.rapid_outgoing_share))
    rapid_directions = [
        direction
        for group in range(rapid_group_count)
        for direction in ["Debit" if group < outgoing_groups else "Credit"]
        * settings.rapid_sequence_size
    ]
    batches.append(
        _make_batch(
            customers,
            np.repeat(rapid_customers, settings.rapid_sequence_size),
            rapid_dates,
            ["Transfer"] * rapid_count,
            rapid_directions,
            rng.uniform(150, 1_500, size=rapid_count),
            ["rapid_movement"] * rapid_count,
            config,
            rng,
            country_registry,
            counterparty_types,
            preferred_counterparty_indices,
            completed_only=True,
        )
    )

    cash_count = scenario_counts["cash_intensive"]
    cash_deposit_count = settings.cash_deposit_count_per_sequence
    cash_withdrawal_count = settings.cash_sequence_size - cash_deposit_count
    cash_types = [
        transaction_type
        for _ in range(cash_group_count)
        for transaction_type in (
            ["Cash deposit"] * cash_deposit_count
            + ["Cash withdrawal"] * cash_withdrawal_count
        )
    ]
    cash_directions = [
        "Credit" if transaction_type == "Cash deposit" else "Debit"
        for transaction_type in cash_types
    ]
    cash_amounts = np.empty(cash_count, dtype=float)
    deposit_mask = np.asarray(cash_types) == "Cash deposit"
    cash_amounts[deposit_mask] = (
        _rule(config, "RULE002").threshold_value
        * rng.uniform(1.05, 1.5, size=int(deposit_mask.sum()))
    )
    cash_amounts[~deposit_mask] = (
        _rule(config, "RULE003").threshold_value
        * rng.uniform(1.05, 1.5, size=int((~deposit_mask).sum()))
    )
    batches.append(
        _make_batch(
            customers,
            np.repeat(cash_customers, settings.cash_sequence_size),
            _sequence_timestamps(
                cash_group_count,
                settings.cash_sequence_size,
                settings.cash_sequence_window_hours * 3_600,
                start,
                end,
                rng,
            ),
            cash_types,
            cash_directions,
            cash_amounts,
            ["cash_intensive"] * cash_count,
            config,
            rng,
            country_registry,
            counterparty_types,
            preferred_counterparty_indices,
            completed_only=True,
        )
    )

    geography_count = scenario_counts["geographic_change"]
    international_threshold = _rule(config, "RULE011").threshold_value
    batches.append(
        _make_batch(
            customers,
            geography_customers,
            _sample_timestamps(geography_count, start, end, rng),
            ["Transfer"] * geography_count,
            ["Debit"] * geography_count,
            np.full(geography_count, international_threshold * 1.5),
            ["geographic_change"] * geography_count,
            config,
            rng,
            country_registry,
            counterparty_types,
            preferred_counterparty_indices,
            forced_country=settings.geographic_change_country_code,
            completed_only=True,
        )
    )

    structuring_count = scenario_counts["structuring_pattern"]
    per_transaction_floor = settings.structuring_aggregate_min_gbp / settings.structuring_sequence_size
    amount_low = min(settings.structuring_transaction_cap_gbp * 0.8, per_transaction_floor * 1.05)
    amount_high = min(settings.structuring_transaction_cap_gbp * 0.9, per_transaction_floor * 1.25)
    batches.append(
        _make_batch(
            customers,
            np.repeat(structuring_customers, settings.structuring_sequence_size),
            _sequence_timestamps(
                structuring_group_count,
                settings.structuring_sequence_size,
                settings.cash_sequence_window_hours * 3_600,
                start,
                end,
                rng,
            ),
            ["Cash deposit"] * structuring_count,
            ["Credit"] * structuring_count,
            rng.uniform(amount_low, amount_high, size=structuring_count),
            ["structuring_pattern"] * structuring_count,
            config,
            rng,
            country_registry,
            counterparty_types,
            preferred_counterparty_indices,
            completed_only=True,
        )
    )

    transactions = pd.concat(batches, ignore_index=True)
    if len(transactions) != total:
        raise RuntimeError(f"generated {len(transactions)} transactions; expected {total}")
    permutation = rng.permutation(len(transactions))
    transactions = transactions.iloc[permutation].reset_index(drop=True)
    transactions.insert(
        0,
        "transaction_id",
        [f"TXN{index:06d}" for index in range(1, len(transactions) + 1)],
    )
    transactions = transactions[TRANSACTION_COLUMNS]

    if transactions["transaction_id"].isna().any() or not transactions["transaction_id"].is_unique:
        raise RuntimeError("generated transaction IDs are not unique and complete")
    if not transactions["customer_id"].isin(customers["customer_id"]).all():
        raise RuntimeError("generated transaction customer references do not resolve")
    if (transactions["amount"] <= 0).any():
        raise RuntimeError("generated transaction amounts must be positive")
    if (transactions["currency"] != config.project.currency).any():
        raise RuntimeError("generated transaction currency does not match project currency")
    if not transactions["transaction_timestamp"].between(start, end).all():
        raise RuntimeError("generated transaction timestamps fall outside the reporting period")
    return transactions


def generate_monitoring_rules(config: GenerationConfig) -> pd.DataFrame:
    """Return the configured rule catalogue in the specified CSV schema."""
    rows = [rule.model_dump() for rule in config.monitoring_rules]
    rules = pd.DataFrame(rows, columns=MONITORING_RULE_COLUMNS)
    if len(rules) != config.record_targets.monitoring_rules:
        raise RuntimeError("generated monitoring-rule count does not match the configured target")
    if rules["rule_id"].isna().any() or not rules["rule_id"].is_unique:
        raise RuntimeError("monitoring-rule IDs must be unique and complete")
    return rules
