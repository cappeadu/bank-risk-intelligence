from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from bank_risk_data.database import (
    DATASET_COLUMNS,
    DATASET_ORDER,
    DatabaseLoadError,
    DatabaseLoadRequest,
    load_curated_csvs,
)


def _write_small_curated_fixture(directory: Path) -> None:
    records = {
        "customers": {"customer_id": "C001", "pep_flag": False},
        "loans": {"loan_id": "L001", "customer_id": "C001", "default_flag": False},
        "repayments": {"repayment_id": "R001", "loan_id": "L001"},
        "loan_monthly_snapshots": {
            "snapshot_id": "S001",
            "loan_id": "L001",
            "snapshot_date": "2025-12-31",
            "default_flag": False,
        },
        "transactions": {"transaction_id": "T001", "customer_id": "C001"},
        "monitoring_rules": {"rule_id": "RULE001", "active_flag": True},
        "alerts": {
            "alert_id": "A001",
            "customer_id": "C001",
            "transaction_id": "T001",
            "rule_id": "RULE001",
        },
        "investigations": {
            "investigation_id": "I001",
            "alert_id": "A001",
            "evidence_reviewed": True,
            "escalation_flag": False,
        },
    }
    directory.mkdir(parents=True)
    for dataset in DATASET_ORDER:
        row = {column: None for column in DATASET_COLUMNS[dataset]}
        row.update(records[dataset])
        pd.DataFrame([row], columns=DATASET_COLUMNS[dataset]).to_csv(
            directory / f"{dataset}.csv", index=False
        )


def test_loads_eight_tables_with_keys_and_row_counts(tmp_path: Path) -> None:
    input_directory = tmp_path / "processed"
    database_path = tmp_path / "banking_risk.sqlite3"
    _write_small_curated_fixture(input_directory)

    result = load_curated_csvs(
        DatabaseLoadRequest(
            input_directory=input_directory,
            database_path=database_path,
        )
    )

    assert result.status == "passed"
    assert result.database_path == database_path
    assert result.row_counts == {dataset: 1 for dataset in DATASET_ORDER}
    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
            if not row[0].startswith("sqlite_")
        }
        assert tables == set(DATASET_ORDER)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute(
            "SELECT pep_flag FROM customers WHERE customer_id = 'C001'"
        ).fetchone() == (0,)
        assert connection.execute(
            "SELECT active_flag FROM monitoring_rules WHERE rule_id = 'RULE001'"
        ).fetchone() == (1,)


def test_repeat_load_replaces_rows_instead_of_duplicating(tmp_path: Path) -> None:
    input_directory = tmp_path / "processed"
    database_path = tmp_path / "banking_risk.sqlite3"
    _write_small_curated_fixture(input_directory)
    request = DatabaseLoadRequest(
        input_directory=input_directory,
        database_path=database_path,
    )

    first = load_curated_csvs(request)
    second = load_curated_csvs(request)

    assert first.row_counts == second.row_counts
    with sqlite3.connect(database_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM customers").fetchone() == (1,)


def test_invalid_foreign_key_rolls_back_previous_database(tmp_path: Path) -> None:
    input_directory = tmp_path / "processed"
    database_path = tmp_path / "banking_risk.sqlite3"
    _write_small_curated_fixture(input_directory)
    request = DatabaseLoadRequest(
        input_directory=input_directory,
        database_path=database_path,
    )
    load_curated_csvs(request)

    loans_path = input_directory / "loans.csv"
    loans = pd.read_csv(loans_path)
    loans.loc[0, "customer_id"] = "C404"
    loans.to_csv(loans_path, index=False)

    with pytest.raises(DatabaseLoadError, match="integrity constraint"):
        load_curated_csvs(request)

    with sqlite3.connect(database_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM customers").fetchone() == (1,)
        assert connection.execute("SELECT COUNT(*) FROM loans").fetchone() == (1,)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_duplicate_snapshot_month_is_rejected(tmp_path: Path) -> None:
    input_directory = tmp_path / "processed"
    database_path = tmp_path / "banking_risk.sqlite3"
    _write_small_curated_fixture(input_directory)
    snapshots_path = input_directory / "loan_monthly_snapshots.csv"
    snapshots = pd.read_csv(snapshots_path)
    snapshots = pd.concat([snapshots, snapshots], ignore_index=True)
    snapshots.to_csv(snapshots_path, index=False)

    with pytest.raises(DatabaseLoadError, match="integrity constraint"):
        load_curated_csvs(
            DatabaseLoadRequest(
                input_directory=input_directory,
                database_path=database_path,
            )
        )

    assert not database_path.exists()


def test_missing_input_file_fails_before_creating_database(tmp_path: Path) -> None:
    input_directory = tmp_path / "processed"
    database_path = tmp_path / "banking_risk.sqlite3"
    _write_small_curated_fixture(input_directory)
    (input_directory / "alerts.csv").unlink()

    with pytest.raises(FileNotFoundError, match="alerts.csv"):
        load_curated_csvs(
            DatabaseLoadRequest(
                input_directory=input_directory,
                database_path=database_path,
            )
        )

    assert not database_path.exists()
