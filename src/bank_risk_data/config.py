"""Load and validate the synthetic data generation configuration."""

from datetime import date
from math import isclose, isfinite
from pathlib import Path
from typing import Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)


def _validate_distribution(weights: dict[str, float]) -> dict[str, float]:
    if not weights:
        raise ValueError("distribution must contain at least one category")
    if any(not isfinite(weight) or weight < 0 for weight in weights.values()):
        raise ValueError("distribution weights must be finite and non-negative")
    if not isclose(sum(weights.values()), 1.0, abs_tol=1e-8):
        raise ValueError("distribution weights must sum to 1.0")
    return weights


class StrictConfigModel(BaseModel):
    """Base model that rejects misspelled settings and blocks reassignment."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ProjectSettings(StrictConfigModel):
    name: str = Field(min_length=1)
    institution: str = Field(min_length=1)
    currency: Literal["GBP"]
    random_seed: int = Field(ge=0)


class GenerationDates(StrictConfigModel):
    reporting_start: date
    reporting_end: date
    loan_origination_start: date
    loan_origination_end: date
    snapshot_frequency: Literal["monthly"]
    snapshot_day: Literal["month_end"]

    @model_validator(mode="after")
    def dates_are_ordered(self) -> "GenerationDates":
        if self.reporting_start > self.reporting_end:
            raise ValueError("reporting_start must be on or before reporting_end")
        if self.loan_origination_start > self.loan_origination_end:
            raise ValueError(
                "loan_origination_start must be on or before loan_origination_end"
            )
        return self


class RecordTargets(StrictConfigModel):
    customers: int = Field(gt=0)
    loans: int = Field(gt=0)
    repayments: int = Field(gt=0)
    loan_monthly_snapshots: int = Field(gt=0)
    transactions: int = Field(gt=0)
    monitoring_rules: int = Field(gt=0)
    alerts: int = Field(gt=0)
    investigations: int = Field(gt=0)
    approximate_target_tolerance: float = Field(ge=0, lt=1)


class DataQualityRates(StrictConfigModel):
    missing_employment_rate: float = Field(ge=0, le=1)
    missing_income_rate: float = Field(ge=0, le=1)
    duplicate_transaction_rate: float = Field(ge=0, le=1)
    invalid_customer_reference_rate: float = Field(ge=0, le=1)


class AgeBand(StrictConfigModel):
    min_age: int = Field(ge=18)
    max_age: int = Field(le=85)
    share: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def age_range_is_valid(self) -> "AgeBand":
        if self.min_age > self.max_age:
            raise ValueError("min_age must be on or below max_age")
        return self


class RiskRatingSettings(StrictConfigModel):
    non_complete_kyc_points: int = Field(ge=0)
    non_clear_screening_points: int = Field(ge=0)
    dormant_customer_points: int = Field(ge=0)
    medium_min_points: int = Field(ge=0)
    medium_max_points: int = Field(ge=0)
    high_min_points: int = Field(ge=0)

    @model_validator(mode="after")
    def score_bands_are_ordered(self) -> "RiskRatingSettings":
        if self.medium_min_points > self.medium_max_points:
            raise ValueError("medium risk score bounds are reversed")
        if self.high_min_points != self.medium_max_points + 1:
            raise ValueError("high_min_points must follow medium_max_points")
        return self


class CustomerGenerationSettings(StrictConfigModel):
    age_bands: list[AgeBand]
    gender_distribution: dict[str, float]
    regions: list[str] = Field(min_length=12, max_length=12)
    region_codes: dict[str, str]
    postcode_area_prefix: str = Field(min_length=1)
    employment_distribution: dict[str, float]
    occupation_groups: dict[str, list[str]]
    income_medians_by_employment: dict[str, float]
    income_lognormal_sigma: float = Field(gt=0)
    income_cap: float = Field(gt=0)
    mass_affluent_min_income: float = Field(gt=0)
    kyc_distribution: dict[str, float]
    pep_rate: float = Field(ge=0, le=1)
    sanctions_distribution: dict[str, float]
    customer_status_distribution: dict[str, float]
    onboarding_channel_distribution: dict[str, float]
    customer_since_policy: Literal["uniform_between_adulthood_and_reporting_end"]
    risk_rating: RiskRatingSettings

    @field_validator(
        "gender_distribution",
        "employment_distribution",
        "kyc_distribution",
        "sanctions_distribution",
        "customer_status_distribution",
        "onboarding_channel_distribution",
    )
    @classmethod
    def distributions_sum_to_one(cls, weights: dict[str, float]) -> dict[str, float]:
        return _validate_distribution(weights)

    @model_validator(mode="after")
    def customer_settings_are_consistent(self) -> "CustomerGenerationSettings":
        if not self.age_bands:
            raise ValueError("at least one age band is required")
        if not isclose(sum(band.share for band in self.age_bands), 1.0, abs_tol=1e-8):
            raise ValueError("age band shares must sum to 1.0")
        ordered_bands = sorted(self.age_bands, key=lambda band: band.min_age)
        if ordered_bands[0].min_age != 18 or ordered_bands[-1].max_age != 85:
            raise ValueError("age bands must cover the agreed range from 18 through 85")
        for previous, current in zip(ordered_bands, ordered_bands[1:]):
            if current.min_age != previous.max_age + 1:
                raise ValueError("age bands must be consecutive and must not overlap")
        if len(self.regions) == 0 or len(set(self.regions)) != len(self.regions):
            raise ValueError("regions must be a non-empty list without duplicates")
        if set(self.region_codes) != set(self.regions):
            raise ValueError("region_codes must contain exactly the configured regions")
        if len(set(self.region_codes.values())) != len(self.region_codes):
            raise ValueError("region codes must be unique")
        if set(self.occupation_groups) != set(self.employment_distribution):
            raise ValueError("occupation_groups must match employment categories")
        if set(self.income_medians_by_employment) != set(self.employment_distribution):
            raise ValueError("income medians must match employment categories")
        if any(not groups for groups in self.occupation_groups.values()):
            raise ValueError("each employment category needs an occupation group")
        if any(value <= 0 for value in self.income_medians_by_employment.values()):
            raise ValueError("income medians must be positive")
        return self


class LoanCountShare(StrictConfigModel):
    loan_count: int = Field(ge=0)
    share: float = Field(ge=0, le=1)


class LoanProductSettings(StrictConfigModel):
    key: str = Field(min_length=1)
    label: str = Field(min_length=1)
    share: float = Field(gt=0, le=1)
    amount_median: float = Field(gt=0)
    amount_min: float = Field(gt=0)
    amount_max: float = Field(gt=0)
    apr_min: float = Field(gt=0)
    apr_max: float = Field(gt=0)
    income_assignment_exponent: float
    purpose_distribution: dict[str, float]

    @field_validator("purpose_distribution")
    @classmethod
    def purposes_sum_to_one(cls, weights: dict[str, float]) -> dict[str, float]:
        return _validate_distribution(weights)

    @model_validator(mode="after")
    def product_values_are_ordered(self) -> "LoanProductSettings":
        if not self.amount_min <= self.amount_median <= self.amount_max:
            raise ValueError("product amount median must be within its amount range")
        if self.apr_min > self.apr_max:
            raise ValueError("apr_min must be on or below apr_max")
        return self


class LoanTermShare(StrictConfigModel):
    months: int = Field(gt=0)
    share: float = Field(gt=0, le=1)


class LoanGenerationSettings(StrictConfigModel):
    customer_loan_count_distribution: list[LoanCountShare]
    customer_selection_income_offset: float = Field(ge=0)
    customer_selection_income_reference: float = Field(gt=0)
    customer_selection_weight_min: float = Field(gt=0)
    customer_selection_weight_max: float = Field(gt=0)
    amount_income_reference: float = Field(gt=0)
    amount_income_weight_min: float = Field(gt=0)
    amount_income_weight_max: float = Field(gt=0)
    amount_lognormal_sigma: float = Field(gt=0)
    products: list[LoanProductSettings]
    terms: list[LoanTermShare]
    term_income_weighting_power: float = Field(ge=0)
    origination_policy: Literal["uniform_after_customer_since"]

    @model_validator(mode="after")
    def loan_settings_are_consistent(self) -> "LoanGenerationSettings":
        if not self.customer_loan_count_distribution:
            raise ValueError("customer loan count distribution cannot be empty")
        if len(
            {item.loan_count for item in self.customer_loan_count_distribution}
        ) != len(self.customer_loan_count_distribution):
            raise ValueError("customer loan count values must be unique")
        if not isclose(
            sum(item.share for item in self.customer_loan_count_distribution),
            1.0,
            abs_tol=1e-8,
        ):
            raise ValueError("customer loan count shares must sum to 1.0")
        if not self.products or not isclose(
            sum(product.share for product in self.products), 1.0, abs_tol=1e-8
        ):
            raise ValueError("loan product shares must sum to 1.0")
        if len({product.key for product in self.products}) != len(self.products):
            raise ValueError("loan product keys must be unique")
        if not self.terms or not isclose(
            sum(term.share for term in self.terms), 1.0, abs_tol=1e-8
        ):
            raise ValueError("loan term shares must sum to 1.0")
        if len({term.months for term in self.terms}) != len(self.terms):
            raise ValueError("loan terms must be unique")
        if self.customer_selection_weight_min > self.customer_selection_weight_max:
            raise ValueError("customer selection weight bounds are reversed")
        if self.amount_income_weight_min > self.amount_income_weight_max:
            raise ValueError("amount income weight bounds are reversed")
        return self


class RepaymentGenerationSettings(StrictConfigModel):
    """Synthetic payment behavior assumptions used to simulate loan history."""

    profile_distribution: dict[str, float]
    outcome_probabilities: dict[str, dict[str, float]]
    payment_burden_income_addon: float = Field(ge=0)
    payment_burden_multiplier_max: float = Field(ge=1)
    partial_payment_min_fraction: float = Field(gt=0, le=1)
    partial_payment_max_fraction: float = Field(gt=0, le=1)
    maximum_payment_delay_days: int = Field(ge=0)
    payment_method_distribution: dict[str, float]

    @field_validator("profile_distribution", "payment_method_distribution")
    @classmethod
    def distributions_sum_to_one(cls, weights: dict[str, float]) -> dict[str, float]:
        return _validate_distribution(weights)

    @field_validator("outcome_probabilities")
    @classmethod
    def each_profile_has_valid_outcomes(
        cls, profiles: dict[str, dict[str, float]]
    ) -> dict[str, dict[str, float]]:
        expected_outcomes = {"On time", "Late", "Partial", "Missed"}
        if not profiles:
            raise ValueError("at least one repayment behavior profile is required")
        for profile, probabilities in profiles.items():
            if set(probabilities) != expected_outcomes:
                raise ValueError(
                    f"{profile!r} must define On time, Late, Partial, and Missed outcomes"
                )
            _validate_distribution(probabilities)
        return profiles

    @model_validator(mode="after")
    def repayment_settings_are_consistent(self) -> "RepaymentGenerationSettings":
        if set(self.profile_distribution) != set(self.outcome_probabilities):
            raise ValueError(
                "repayment profiles must match the configured outcome probability profiles"
            )
        if self.partial_payment_min_fraction > self.partial_payment_max_fraction:
            raise ValueError("partial payment fraction bounds are reversed")
        return self


class TransactionGenerationSettings(StrictConfigModel):
    """Fictional transaction patterns for the synthetic evaluation dataset."""

    scenario_distribution: dict[str, float]
    transaction_type_distribution: dict[str, float]
    channel_distribution: dict[str, float]
    transaction_status_distribution: dict[str, float]
    counterparty_country_distribution: dict[str, float]
    transaction_amount_median_gbp: float = Field(gt=0)
    transaction_amount_lognormal_sigma: float = Field(gt=0)
    income_amount_weight: float = Field(ge=0)
    high_value_transfer_multiplier: float = Field(gt=1)
    rapid_sequence_size: int = Field(ge=2)
    rapid_sequence_window_minutes: int = Field(gt=0)
    rapid_outgoing_share: float = Field(ge=0, le=1)
    cash_sequence_size: int = Field(ge=3)
    cash_deposit_count_per_sequence: int = Field(ge=3)
    cash_sequence_window_hours: int = Field(gt=0)
    structuring_sequence_size: int = Field(ge=3)
    structuring_transaction_cap_gbp: float = Field(gt=0)
    structuring_aggregate_min_gbp: float = Field(gt=0)
    dormant_sequence_size: int = Field(ge=1)
    dormant_inactivity_days: int = Field(gt=0)
    domestic_country_code: str = Field(min_length=2, max_length=3)
    geographic_change_country_code: str = Field(min_length=2, max_length=3)
    counterparty_registry_size: int = Field(ge=100)
    preferred_counterparty_count: int = Field(ge=1)
    preferred_counterparty_share: float = Field(ge=0, le=1)

    @field_validator(
        "scenario_distribution",
        "transaction_type_distribution",
        "channel_distribution",
        "transaction_status_distribution",
        "counterparty_country_distribution",
    )
    @classmethod
    def distributions_sum_to_one(cls, weights: dict[str, float]) -> dict[str, float]:
        return _validate_distribution(weights)

    @model_validator(mode="after")
    def transaction_settings_are_consistent(self) -> "TransactionGenerationSettings":
        expected_scenarios = {
            "normal_activity",
            "high_value_transfer",
            "rapid_movement",
            "cash_intensive",
            "geographic_change",
            "structuring_pattern",
            "dormant_account_activity",
        }
        if set(self.scenario_distribution) != expected_scenarios:
            raise ValueError("transaction scenario distribution must define the seven specified scenarios")
        required_types = {
            "Transfer",
            "Cash withdrawal",
            "Cash deposit",
            "Card payment",
            "Direct debit",
            "Other",
        }
        if not required_types.issubset(self.transaction_type_distribution):
            raise ValueError("transaction type distribution must include every specified type")
        if self.domestic_country_code == self.geographic_change_country_code:
            raise ValueError("geographic change country must differ from the domestic country")
        if self.geographic_change_country_code not in self.counterparty_country_distribution:
            raise ValueError("geographic change country must be in the counterparty country distribution")
        if self.preferred_counterparty_count > self.counterparty_registry_size:
            raise ValueError("preferred counterparties cannot exceed registry size")
        if self.cash_deposit_count_per_sequence >= self.cash_sequence_size:
            raise ValueError("cash sequence must include at least one withdrawal")
        if (
            self.structuring_transaction_cap_gbp * self.structuring_sequence_size
            < self.structuring_aggregate_min_gbp
        ):
            raise ValueError("structuring sequence cannot reach its aggregate minimum")
        return self


class MonitoringRuleSetting(StrictConfigModel):
    """One synthetic rule definition stored in monitoring_rules.csv."""

    rule_id: str = Field(pattern=r"^RULE\d{3}$")
    rule_name: str = Field(min_length=1)
    rule_category: Literal["value", "velocity", "cash", "geography", "dormancy", "other"]
    rule_description: str = Field(min_length=1)
    threshold_value: float = Field(gt=0)
    threshold_unit: Literal["GBP", "count", "minutes", "days", "ratio", "multiple", "countries"]
    lookback_period_hours: int = Field(ge=0)
    severity: Literal["Low", "Medium", "High", "Critical"]
    active_flag: bool
    effective_from: date
    effective_to: date | None = None

    @model_validator(mode="after")
    def effective_dates_are_ordered(self) -> "MonitoringRuleSetting":
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("rule effective_to must be on or after effective_from")
        return self


class InvestigationGenerationSettings(StrictConfigModel):
    """Synthetic review workflow choices for alert-linked investigations."""

    closed_count: int = Field(ge=0)
    open_count: int = Field(ge=0)
    assignment_delay_days_max: int = Field(ge=0)
    start_delay_days_max: int = Field(ge=0)
    closure_delay_days_min: int = Field(ge=1)
    closure_delay_days_max: int = Field(ge=1)
    closed_outcome_distribution: dict[str, float]
    open_status_distribution: dict[str, float]

    @field_validator("closed_outcome_distribution", "open_status_distribution")
    @classmethod
    def investigation_distributions_sum_to_one(
        cls, weights: dict[str, float]
    ) -> dict[str, float]:
        return _validate_distribution(weights)

    @model_validator(mode="after")
    def investigation_settings_are_consistent(self) -> "InvestigationGenerationSettings":
        if self.closure_delay_days_min > self.closure_delay_days_max:
            raise ValueError("minimum closure delay cannot exceed maximum closure delay")
        if set(self.open_status_distribution) != {"Open", "In progress"}:
            raise ValueError("open investigation status distribution must define Open and In progress")
        if not self.closed_outcome_distribution:
            raise ValueError("closed investigations require at least one outcome")
        return self


class GenerationConfig(StrictConfigModel):
    """Validated settings shared by generation and validation functions."""

    project: ProjectSettings
    dates: GenerationDates
    record_targets: RecordTargets
    data_quality: DataQualityRates
    customer_generation: CustomerGenerationSettings
    loan_generation: LoanGenerationSettings
    repayment_generation: RepaymentGenerationSettings
    transaction_generation: TransactionGenerationSettings
    monitoring_rules: list[MonitoringRuleSetting]
    investigation_generation: InvestigationGenerationSettings

    @model_validator(mode="after")
    def loan_allocation_matches_target(self) -> "GenerationConfig":
        expected_loan_count = sum(
            item.loan_count * item.share * self.record_targets.customers
            for item in self.loan_generation.customer_loan_count_distribution
        )
        if not isclose(
            expected_loan_count,
            self.record_targets.loans,
            abs_tol=0.5,
        ):
            raise ValueError(
                "customer loan count distribution does not reconcile to the loan target"
            )
        rule_ids = [rule.rule_id for rule in self.monitoring_rules]
        expected_rule_ids = [f"RULE{index:03d}" for index in range(1, 16)]
        if len(self.monitoring_rules) != self.record_targets.monitoring_rules:
            raise ValueError(
                "monitoring rule definitions must match the configured rule target"
            )
        if rule_ids != expected_rule_ids:
            raise ValueError("monitoring rules must define RULE001 through RULE015 in order")
        if (
            self.investigation_generation.closed_count
            + self.investigation_generation.open_count
            != self.record_targets.investigations
        ):
            raise ValueError(
                "closed and open investigation counts must sum to the investigation target"
            )
        return self


def load_generation_config(path: str | Path) -> GenerationConfig:
    """Read YAML settings and return a validated configuration.

    Args:
        path: Path to the YAML configuration file.

    Raises:
        FileNotFoundError: If the requested configuration file does not exist.
        ValueError: If the YAML is malformed or does not match the config schema.
    """
    config_path = Path(path)

    try:
        with config_path.open("r", encoding="utf-8") as config_file:
            raw_config = yaml.safe_load(config_file)
    except FileNotFoundError:
        raise FileNotFoundError(
            f"Generation configuration file not found: {config_path}"
        ) from None
    except yaml.YAMLError as error:
        raise ValueError(f"Could not parse YAML configuration at {config_path}") from error

    if not isinstance(raw_config, dict):
        raise ValueError(f"Configuration at {config_path} must contain a YAML mapping")

    try:
        return GenerationConfig.model_validate(raw_config)
    except ValidationError as error:
        raise ValueError(f"Invalid generation configuration at {config_path}:\n{error}") from error
