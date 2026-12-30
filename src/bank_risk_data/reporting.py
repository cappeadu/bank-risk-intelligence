"""Write validation, data-quality, and generation-summary reports."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from bank_risk_data.config import GenerationConfig
from bank_risk_data.curation import CurationResult
from bank_risk_data.validation import (
    DataQualityReport,
    GenerationSummary,
    ValidationReport,
    build_data_quality_report,
    build_generation_summary,
    validate_curated_datasets,
)


class ReportBundle(BaseModel):
    """The three reports created after dataset generation and curation."""

    model_config = ConfigDict(frozen=True)

    validation: ValidationReport
    data_quality: DataQualityReport
    generation_summary: GenerationSummary


def build_reports(
    result: CurationResult,
    config: GenerationConfig,
    output_root: str | Path,
) -> ReportBundle:
    """Build deterministic report data from the generated datasets."""
    validation = validate_curated_datasets(result, config)
    return ReportBundle(
        validation=validation,
        data_quality=build_data_quality_report(result, config, validation),
        generation_summary=build_generation_summary(result, config, str(output_root)),
    )


def write_reports(
    reports: ReportBundle,
    report_directory: str | Path,
) -> dict[str, Path]:
    """Write three readable, machine-parseable JSON reports."""
    if not isinstance(reports, ReportBundle):
        raise TypeError("reports must be a ReportBundle instance")
    directory = Path(report_directory)
    directory.mkdir(parents=True, exist_ok=True)
    report_models: dict[str, BaseModel] = {
        "validation_report.json": reports.validation,
        "data_quality_report.json": reports.data_quality,
        "generation_summary.json": reports.generation_summary,
    }
    written: dict[str, Path] = {}
    for filename, report in report_models.items():
        path = directory / filename
        try:
            path.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            raise OSError(f"could not write report file {path}: {exc}") from exc
        written[filename] = path
    return written
