from pathlib import Path

import pytest
import yaml

from bank_risk_data.config import load_generation_config


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "config" / "generation_config.yaml"


def test_loads_project_configuration():
    config = load_generation_config(CONFIG_PATH)

    assert config.project.random_seed == 42
    assert config.project.currency == "GBP"
    assert config.record_targets.customers == 5_000
    assert config.record_targets.loans == 10_000
    assert config.record_targets.approximate_target_tolerance == 0.05
    assert config.investigation_generation.investigation_rate == 0.70
    assert config.investigation_generation.closed_share == 0.80


def test_rejects_dates_when_reporting_period_is_reversed(tmp_path):
    raw_config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    raw_config["dates"]["reporting_start"] = "2026-01-01"
    invalid_path = tmp_path / "invalid_config.yaml"
    invalid_path.write_text(yaml.safe_dump(raw_config), encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid generation configuration"):
        load_generation_config(invalid_path)


def test_missing_configuration_has_clear_error(tmp_path):
    missing_path = tmp_path / "does_not_exist.yaml"

    with pytest.raises(FileNotFoundError, match="Generation configuration file not found"):
        load_generation_config(missing_path)
