"""Generate the synthetic customer population."""

from datetime import date, datetime, time

import numpy as np
import pandas as pd

from bank_risk_data.config import GenerationConfig
from bank_risk_data.generators.common import (
    add_years_clamped,
    age_on,
    allocate_counts,
    sample_categories,
    uniform_date,
)

CUSTOMER_COLUMNS = [
    "customer_id",
    "date_of_birth",
    "age",
    "gender",
    "region",
    "postcode_area",
    "employment_status",
    "occupation_group",
    "annual_income",
    "customer_segment",
    "customer_since",
    "onboarding_channel",
    "kyc_status",
    "pep_flag",
    "sanctions_screening_status",
    "customer_status",
    "risk_rating",
    "primary_account_id",
    "created_at",
]


def _sample_ages(config: GenerationConfig, rng: np.random.Generator) -> list[int]:
    settings = config.customer_generation
    total = config.record_targets.customers
    band_shares = {index: band.share for index, band in enumerate(settings.age_bands)}
    band_counts = allocate_counts(total, band_shares)
    ages: list[int] = []
    for index, band in enumerate(settings.age_bands):
        ages.extend(
            rng.integers(
                band.min_age, band.max_age + 1, size=band_counts[index]
            ).tolist()
        )
    rng.shuffle(ages)
    return ages


def _date_of_birth_for_age(
    age: int, reference_date: date, rng: np.random.Generator
) -> date:
    latest = add_years_clamped(reference_date, -age)
    earliest = add_years_clamped(reference_date, -(age + 1))
    earliest = date.fromordinal(earliest.toordinal() + 1)
    return uniform_date(earliest, latest, rng)


def _risk_rating(
    kyc_status: str,
    screening_status: str,
    customer_status: str,
    config: GenerationConfig,
) -> str:
    settings = config.customer_generation.risk_rating
    score = 0
    if kyc_status != "Complete":
        score += settings.non_complete_kyc_points
    if screening_status != "Clear":
        score += settings.non_clear_screening_points
    if customer_status == "Dormant":
        score += settings.dormant_customer_points

    if score >= settings.high_min_points:
        return "High"
    if settings.medium_min_points <= score <= settings.medium_max_points:
        return "Medium"
    return "Low"


def generate_customers(
    config: GenerationConfig, rng: np.random.Generator
) -> pd.DataFrame:
    """Generate customer rows from validated settings and a seeded RNG.

    Employment and income are complete in this base dataset. The approved raw
    missing-value defects are added by the later raw-data preparation stage.
    """
    settings = config.customer_generation
    total = config.record_targets.customers
    reference_date = config.dates.reporting_end

    ages = _sample_ages(config, rng)
    births = [_date_of_birth_for_age(age, reference_date, rng) for age in ages]
    genders = sample_categories(total, settings.gender_distribution, rng)
    regions = sample_categories(total, {region: 1 for region in settings.regions}, rng)
    employment = sample_categories(total, settings.employment_distribution, rng)
    kyc_statuses = sample_categories(total, settings.kyc_distribution, rng)
    screening_statuses = sample_categories(total, settings.sanctions_distribution, rng)
    customer_statuses = sample_categories(
        total, settings.customer_status_distribution, rng
    )
    onboarding_channels = sample_categories(
        total, settings.onboarding_channel_distribution, rng
    )
    pep_values = sample_categories(
        total, {False: 1 - settings.pep_rate, True: settings.pep_rate}, rng
    )

    incomes = np.empty(total, dtype=float)
    for status, median in settings.income_medians_by_employment.items():
        row_indices = [
            index for index, value in enumerate(employment) if value == status
        ]
        draws = rng.lognormal(
            mean=np.log(median),
            sigma=settings.income_lognormal_sigma,
            size=len(row_indices),
        )
        incomes[row_indices] = np.clip(draws, 0, settings.income_cap)
    incomes = np.round(incomes, 2)

    rows = []
    for index in range(total):
        customer_since_min = add_years_clamped(births[index], 18)
        while age_on(births[index], customer_since_min) < 18:
            customer_since_min = date.fromordinal(customer_since_min.toordinal() + 1)
        customer_since = uniform_date(customer_since_min, reference_date, rng)
        region_code = settings.region_codes[regions[index]]
        sub_area = int(rng.integers(1, 51))
        employment_status = employment[index]
        occupation_options = settings.occupation_groups[employment_status]
        occupation_group = occupation_options[
            int(rng.integers(0, len(occupation_options)))
        ]
        income = float(incomes[index])

        rows.append(
            {
                "customer_id": f"CUST{index + 1:06d}",
                "date_of_birth": births[index],
                "age": age_on(births[index], reference_date),
                "gender": genders[index],
                "region": regions[index],
                "postcode_area": (
                    f"{settings.postcode_area_prefix}-{region_code}-A{sub_area:02d}"
                ),
                "employment_status": employment_status,
                "occupation_group": occupation_group,
                "annual_income": income,
                "customer_segment": (
                    "Mass affluent"
                    if income >= settings.mass_affluent_min_income
                    else "Retail"
                ),
                "customer_since": customer_since,
                "onboarding_channel": onboarding_channels[index],
                "kyc_status": kyc_statuses[index],
                "pep_flag": bool(pep_values[index]),
                "sanctions_screening_status": screening_statuses[index],
                "customer_status": customer_statuses[index],
                "risk_rating": _risk_rating(
                    kyc_statuses[index],
                    screening_statuses[index],
                    customer_statuses[index],
                    config,
                ),
                "primary_account_id": f"ACCT{index + 1:06d}",
                "created_at": datetime.combine(customer_since, time(hour=12)),
            }
        )

    return pd.DataFrame(rows, columns=CUSTOMER_COLUMNS)
