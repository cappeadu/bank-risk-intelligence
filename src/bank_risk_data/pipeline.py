"""Coordinate all in-memory synthetic dataset generators in dependency order."""

import logging
from pathlib import Path
from typing import ClassVar

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, model_validator

from bank_risk_data.config import GenerationConfig
from bank_risk_data.generators.alert_investigation_stage import (
    generate_alerts_and_investigations,
)
from bank_risk_data.generators.customers import generate_customers
from bank_risk_data.generators.loan_history import generate_loan_history
from bank_risk_data.generators.loans import generate_loans
from bank_risk_data.generators.transaction_stage import generate_transaction_monitoring

logger = logging.getLogger(__name__)

DATASET_ORDER = (
    "customers",
    "loans",
    "repayments",
    "loan_monthly_snapshots",
    "transactions",
    "monitoring_rules",
    "alerts",
    "investigations",
)


class GeneratedDatasets(BaseModel):
    """Typed container for the eight datasets produced by the pipeline."""

    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True)

    customers: pd.DataFrame
    loans: pd.DataFrame
    repayments: pd.DataFrame
    loan_monthly_snapshots: pd.DataFrame
    transactions: pd.DataFrame
    monitoring_rules: pd.DataFrame
    alerts: pd.DataFrame
    investigations: pd.DataFrame

    dataset_order: ClassVar[tuple[str, ...]] = DATASET_ORDER

    @model_validator(mode="after")
    def columns_are_unique(self) -> "GeneratedDatasets":
        for name in self.dataset_order:
            frame = getattr(self, name)
            if frame.columns.duplicated().any():
                raise ValueError(f"generated dataset {name!r} has duplicate column names")
        return self

    def as_ordered_dict(self) -> dict[str, pd.DataFrame]:
        """Return datasets in the required generation and output order."""
        return {name: getattr(self, name) for name in self.dataset_order}


def generate_all_datasets(config: GenerationConfig) -> GeneratedDatasets:
    """Generate all eight synthetic datasets using one configured random seed.

    This function keeps all datasets in memory. Writing raw or curated CSVs,
    introducing data-quality defects, and producing reports belong to later
    pipeline stages.
    """
    if not isinstance(config, GenerationConfig):
        raise TypeError("config must be a validated GenerationConfig instance")

    rng = np.random.default_rng(config.project.random_seed)
    logger.info(
        "Starting in-memory synthetic dataset generation (seed=%s)",
        config.project.random_seed,
    )

    customers = generate_customers(config, rng)
    loans = generate_loans(customers, config, rng)

    loan_history = generate_loan_history(loans, customers, config, rng)
    transaction_stage = generate_transaction_monitoring(customers, config, rng)
    alert_stage = generate_alerts_and_investigations(
        transaction_stage.transactions,
        transaction_stage.monitoring_rules,
        customers,
        config,
        rng,
    )

    datasets = GeneratedDatasets(
        customers=customers,
        loans=loan_history.loans,
        repayments=loan_history.repayments,
        loan_monthly_snapshots=loan_history.loan_monthly_snapshots,
        transactions=transaction_stage.transactions,
        monitoring_rules=transaction_stage.monitoring_rules,
        alerts=alert_stage.alerts,
        investigations=alert_stage.investigations,
    )
    logger.info(
        "Completed in-memory synthetic dataset generation: %s",
        {name: len(frame) for name, frame in datasets.as_ordered_dict().items()},
    )
    return datasets


def generate_raw_and_curated_datasets(
    config: GenerationConfig,
    output_root: str | Path = "data",
) -> "CurationResult":
    """Generate, defect, curate, and save all eight synthetic datasets.

    Data-quality injection uses a deterministic seed stream derived from the
    configured project seed, leaving the generated source datasets unchanged.
    It also writes validation, data-quality, and generation-summary reports.
    A failed check is recorded to disk before the pipeline raises an error.
    """
    if not isinstance(config, GenerationConfig):
        raise TypeError("config must be a validated GenerationConfig instance")

    # Import here to keep GeneratedDatasets independent from the curation layer,
    # which uses that class as its input and output contract.
    from bank_risk_data.curation import CurationResult, curate_datasets
    from bank_risk_data.defects import inject_raw_data_quality_defects
    from bank_risk_data.outputs import write_curation_outputs

    generated = generate_all_datasets(config)
    defect_rng = np.random.default_rng(config.project.random_seed + 1)
    raw = inject_raw_data_quality_defects(generated, config, defect_rng)
    result = curate_datasets(raw)
    written = write_curation_outputs(result, output_root)
    logger.info("Wrote raw and curated datasets: %s", written)
    validate_and_report_existing_outputs(config, output_root)
    return result


def validate_and_report_existing_outputs(
    config: GenerationConfig,
    output_root: str | Path = "data",
) -> "ReportBundle":
    """Validate previously generated CSVs and write the three reports.

    This is useful after the raw and curated files already exist. Reports are
    written before a failed validation raises an error.
    """
    if not isinstance(config, GenerationConfig):
        raise TypeError("config must be a validated GenerationConfig instance")
    from bank_risk_data.outputs import load_curation_outputs
    from bank_risk_data.reporting import ReportBundle, build_reports, write_reports

    result = load_curation_outputs(output_root)
    reports = build_reports(result, config, output_root)
    report_paths = write_reports(reports, Path(output_root) / "reports")
    logger.info("Wrote data-generation reports: %s", report_paths)
    failures = reports.validation.failed_checks
    if reports.data_quality.overall_status == "failed" or failures:
        failed_ids = [check.check_id for check in failures]
        raise ValueError(
            "data-generation validation failed; review "
            f"{report_paths['validation_report.json']} and "
            f"{report_paths['data_quality_report.json']} (checks: {failed_ids})"
        )
    return reports
