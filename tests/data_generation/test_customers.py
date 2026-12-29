from collections import Counter
from datetime import date

import numpy as np
import pandas as pd

from bank_risk_data.config import load_generation_config
from bank_risk_data.generators.common import age_on, allocate_counts
from bank_risk_data.generators.customers import CUSTOMER_COLUMNS, generate_customers


def test_customer_schema_counts_and_primary_keys():
    config = load_generation_config("config/generation_config.yaml")
    customers = generate_customers(config, np.random.default_rng(config.project.random_seed))

    assert len(customers) == config.record_targets.customers == 5_000
    assert customers.columns.tolist() == CUSTOMER_COLUMNS
    assert customers["customer_id"].is_unique
    assert customers["primary_account_id"].is_unique
    assert customers.notna().all().all()


def test_customer_age_employment_and_gender_rules():
    config = load_generation_config("config/generation_config.yaml")
    customers = generate_customers(config, np.random.default_rng(42))
    reference_date = config.dates.reporting_end

    assert all(
        age_on(birth, reference_date) == age
        for birth, age in zip(customers["date_of_birth"], customers["age"])
    )
    assert customers["age"].between(18, 85).all()
    assert Counter(customers["employment_status"]) == Counter(
        {
            category: count
            for category, count in allocate_counts(
                len(customers), config.customer_generation.employment_distribution
            ).items()
        }
    )
    assert Counter(customers["gender"]) == Counter(
        allocate_counts(len(customers), config.customer_generation.gender_distribution)
    )
    for band in config.customer_generation.age_bands:
        actual = customers["age"].between(band.min_age, band.max_age).sum()
        expected = allocate_counts(
            len(customers),
            {index: item.share for index, item in enumerate(config.customer_generation.age_bands)},
        )[config.customer_generation.age_bands.index(band)]
        assert actual == expected


def test_customer_onboarding_income_segments_and_risk_are_derived():
    config = load_generation_config("config/generation_config.yaml")
    customers = generate_customers(config, np.random.default_rng(42))
    settings = config.customer_generation

    for row in customers.itertuples(index=False):
        assert age_on(row.date_of_birth, row.customer_since) >= 18
        assert row.customer_since <= config.dates.reporting_end
        assert row.created_at.date() == row.customer_since
        assert row.postcode_area.startswith("SYN-")
        expected_segment = (
            "Mass affluent"
            if row.annual_income >= settings.mass_affluent_min_income
            else "Retail"
        )
        assert row.customer_segment == expected_segment

        points = 0
        if row.kyc_status != "Complete":
            points += settings.risk_rating.non_complete_kyc_points
        if row.sanctions_screening_status != "Clear":
            points += settings.risk_rating.non_clear_screening_points
        if row.customer_status == "Dormant":
            points += settings.risk_rating.dormant_customer_points
        expected_rating = (
            "High"
            if points >= settings.risk_rating.high_min_points
            else "Medium"
            if settings.risk_rating.medium_min_points <= points <= settings.risk_rating.medium_max_points
            else "Low"
        )
        assert row.risk_rating == expected_rating

    assert customers["annual_income"].between(0, settings.income_cap).all()
    assert int(customers["pep_flag"].sum()) == round(
        len(customers) * settings.pep_rate
    )
    assert set(customers["region"]) == set(settings.regions)
    assert customers["customer_since"].map(lambda value: isinstance(value, date)).all()


def test_customer_generation_is_reproducible():
    config = load_generation_config("config/generation_config.yaml")
    first = generate_customers(config, np.random.default_rng(42))
    second = generate_customers(config, np.random.default_rng(42))

    pd.testing.assert_frame_equal(first, second)
