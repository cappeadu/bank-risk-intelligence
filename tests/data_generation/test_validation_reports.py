from pathlib import Path
import json

import numpy as np
import yaml

from bank_risk_data.config import GenerationConfig
from bank_risk_data.curation import curate_datasets
from bank_risk_data.defects import inject_raw_data_quality_defects
from bank_risk_data.outputs import load_curation_outputs, write_curation_outputs
from bank_risk_data.pipeline import generate_all_datasets
from bank_risk_data.reporting import build_reports, write_reports


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _small_config() -> GenerationConfig:
    raw_config = yaml.safe_load(
        (PROJECT_ROOT / "config/generation_config.yaml").read_text(encoding="utf-8")
    )
    raw_config["record_targets"].update(customers=200, loans=400, transactions=10_000)
    return GenerationConfig.model_validate(raw_config)


def test_reports_validate_dataset_logic_defects_and_written_json(tmp_path: Path):
    initial_config = _small_config()
    generated = generate_all_datasets(initial_config)

    # The test uses the generated loan-history volume as its local approximate
    # target so this small fixture tests integrity rather than production scale.
    config_data = initial_config.model_dump(mode="python")
    config_data["record_targets"]["repayments"] = len(generated.repayments)
    config_data["record_targets"]["loan_monthly_snapshots"] = len(
        generated.loan_monthly_snapshots
    )
    config = GenerationConfig.model_validate(config_data)
    raw = inject_raw_data_quality_defects(
        generated, config, np.random.default_rng(config.project.random_seed + 1)
    )
    curated = curate_datasets(raw)
    write_curation_outputs(curated, tmp_path / "data")
    loaded = load_curation_outputs(tmp_path / "data")
    reports = build_reports(loaded, config, tmp_path / "data")

    assert reports.validation.overall_status == "passed", [
        (check.check_id, check.details) for check in reports.validation.failed_checks
    ]
    assert reports.validation.failed_checks == []
    assert reports.data_quality.overall_status == "passed"
    assert len(reports.data_quality.defects) == 4
    assert reports.generation_summary.row_counts["curated"]["transactions"] == 10_000
    assert reports.generation_summary.row_counts["raw"]["transactions"] == 10_015

    written = write_reports(reports, tmp_path / "data/reports")
    assert set(written) == {
        "validation_report.json",
        "data_quality_report.json",
        "generation_summary.json",
    }
    assert all(path.is_file() for path in written.values())
    validation_json = json.loads(written["validation_report.json"].read_text(encoding="utf-8"))
    assert validation_json["overall_status"] == "passed"
    assert validation_json["checks"]
