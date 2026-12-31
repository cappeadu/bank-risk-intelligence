from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from bank_risk_data.credit_risk.dataset import (
    FEATURE_COLUMNS,
    CreditRiskDataError,
    _add_calendar_months,
    load_training_rows,
    prepare_dataset,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
QUERY_PATH = PROJECT_ROOT / "sql/credit_risk/default_12_month_training_population.sql"


def _rows() -> pd.DataFrame:
    return pd.DataFrame(
        [
            ("L001", "personal", 5000, 12.0, 24, "home", "2022-01-15", "2022-12-31"),
            ("L002", "auto", 12000, 8.0, 36, "vehicle", "2022-02-01", None),
            ("L003", "personal", 7000, 10.0, 24, "other", "2023-04-30", "2024-04-29"),
            ("L004", "auto", 15000, 7.0, 48, "vehicle", "2023-05-01", "2024-05-02"),
            ("L005", "personal", 8000, 9.0, 36, "home", "2024-02-29", "2025-02-28"),
            ("L006", "auto", 14000, 6.0, 48, "vehicle", "2024-02-28", "2025-03-01"),
            ("L007", "personal", 4000, 13.0, 12, "other", "2024-06-01", None),
            ("L008", "auto", 18000, 5.0, 60, "vehicle", "2024-08-01", "2024-09-01"),
        ],
        columns=[
            "loan_id",
            "loan_product_type",
            "loan_amount",
            "annual_interest_rate",
            "loan_term_months",
            "loan_purpose",
            "origination_date",
            "default_date",
        ],
    )


def test_calendar_month_horizon_clamps_leap_day() -> None:
    assert _add_calendar_months(date(2024, 2, 29), 12) == date(2025, 2, 28)


def test_preparation_uses_12_month_target_and_chronological_split() -> None:
    dataset = prepare_dataset(_rows())

    assert dataset.row_counts == {"train": 4, "test": 4}
    assert dataset.positive_counts == {"train": 2, "test": 2}
    assert dataset.train_labels.tolist() == [1, 0, 1, 0]
    assert dataset.test_labels.tolist() == [1, 0, 0, 1]
    assert tuple(dataset.train_features.columns) == FEATURE_COLUMNS
    assert not {"default_date", "default_flag", "loan_status"}.intersection(
        dataset.train_features.columns
    )


def test_preparation_rejects_unsupported_origination_year() -> None:
    rows = _rows()
    rows.loc[0, "origination_date"] = "2025-01-01"
    with pytest.raises(CreditRiskDataError, match="origination years 2022–2024"):
        prepare_dataset(rows)


def test_saved_query_excludes_loans_without_full_follow_up(tmp_path: Path) -> None:
    database_path = tmp_path / "loans.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE loans (
                loan_id TEXT PRIMARY KEY,
                loan_product_type TEXT,
                loan_amount REAL,
                annual_interest_rate REAL,
                loan_term_months INTEGER,
                loan_purpose TEXT,
                origination_date TEXT,
                default_date TEXT
            )
            """
        )
        connection.executemany(
            "INSERT INTO loans VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("L22", "personal", 5000, 10, 24, "home", "2022-01-01", None),
                ("L24", "auto", 12000, 7, 36, "vehicle", "2024-12-31", None),
                ("L25", "auto", 12000, 7, 36, "vehicle", "2025-01-01", None),
            ],
        )

    rows = load_training_rows(database_path, QUERY_PATH)
    assert rows["loan_id"].tolist() == ["L22", "L24"]


def test_preparation_rejects_missing_model_feature() -> None:
    rows = _rows()
    rows.loc[0, "loan_amount"] = None
    with pytest.raises(CreditRiskDataError, match="contract features contain missing"):
        prepare_dataset(rows)
