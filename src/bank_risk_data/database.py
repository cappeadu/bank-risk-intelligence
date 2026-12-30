"""Load the curated synthetic datasets into a local SQLite database."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator

from bank_risk_data.generators.alerts import ALERT_COLUMNS
from bank_risk_data.generators.customers import CUSTOMER_COLUMNS
from bank_risk_data.generators.investigations import INVESTIGATION_COLUMNS
from bank_risk_data.generators.loan_performance import LOAN_COLUMNS
from bank_risk_data.generators.repayments import REPAYMENT_COLUMNS
from bank_risk_data.generators.snapshots import SNAPSHOT_COLUMNS
from bank_risk_data.generators.transactions import (
    MONITORING_RULE_COLUMNS,
    TRANSACTION_COLUMNS,
)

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

DATASET_COLUMNS: dict[str, tuple[str, ...]] = {
    "customers": tuple(CUSTOMER_COLUMNS),
    "loans": tuple(LOAN_COLUMNS),
    "repayments": tuple(REPAYMENT_COLUMNS),
    "loan_monthly_snapshots": tuple(SNAPSHOT_COLUMNS),
    "transactions": tuple(TRANSACTION_COLUMNS),
    "monitoring_rules": tuple(MONITORING_RULE_COLUMNS),
    "alerts": tuple(ALERT_COLUMNS),
    "investigations": tuple(INVESTIGATION_COLUMNS),
}

INTEGER_COLUMNS = {
    "age",
    "loan_term_months",
    "days_past_due",
    "days_late",
    "lookback_period_hours",
    "priority_score",
    "investigation_duration_days",
}
REAL_COLUMNS = {
    "annual_income",
    "loan_amount",
    "annual_interest_rate",
    "monthly_installment",
    "outstanding_balance",
    "total_amount_repaid",
    "scheduled_amount",
    "amount_paid",
    "opening_balance",
    "closing_balance",
    "scheduled_payment",
    "actual_payment",
    "arrears_amount",
    "amount",
    "threshold_value",
}
BOOLEAN_COLUMNS = {
    "pep_flag",
    "default_flag",
    "active_flag",
    "evidence_reviewed",
    "escalation_flag",
}

PRIMARY_KEYS = {
    "customers": ("customer_id",),
    "loans": ("loan_id",),
    "repayments": ("repayment_id",),
    "loan_monthly_snapshots": ("snapshot_id",),
    "transactions": ("transaction_id",),
    "monitoring_rules": ("rule_id",),
    "alerts": ("alert_id",),
    "investigations": ("investigation_id",),
}

REQUIRED_RELATIONSHIPS = {
    "loans": (("customer_id", "customers", "customer_id"),),
    "repayments": (("loan_id", "loans", "loan_id"),),
    "loan_monthly_snapshots": (("loan_id", "loans", "loan_id"),),
    "transactions": (("customer_id", "customers", "customer_id"),),
    "alerts": (
        ("customer_id", "customers", "customer_id"),
        ("transaction_id", "transactions", "transaction_id"),
        ("rule_id", "monitoring_rules", "rule_id"),
    ),
    "investigations": (("alert_id", "alerts", "alert_id"),),
}

REQUIRED_COLUMNS = {
    "customers": {"customer_id"},
    "loans": {"loan_id", "customer_id"},
    "repayments": {"repayment_id", "loan_id"},
    "loan_monthly_snapshots": {"snapshot_id", "loan_id", "snapshot_date"},
    "transactions": {"transaction_id", "customer_id"},
    "monitoring_rules": {"rule_id"},
    "alerts": {"alert_id", "customer_id", "transaction_id", "rule_id"},
    "investigations": {"investigation_id", "alert_id"},
}


class DatabaseLoadError(RuntimeError):
    """Raised when curated CSVs cannot be loaded safely."""


class DatabaseLoadRequest(BaseModel):
    """Validated input paths for a curated-data database load."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    input_directory: Path = Path("data/processed")
    database_path: Path = Path("data/banking_risk.sqlite3")

    @model_validator(mode="after")
    def paths_are_distinct(self) -> "DatabaseLoadRequest":
        if self.input_directory.resolve() == self.database_path.resolve():
            raise ValueError("database_path must not be the curated CSV directory")
        return self


class DatabaseLoadSummary(BaseModel):
    """Validated result returned after all tables pass load checks."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    database_path: Path
    row_counts: dict[str, int]
    status: Literal["passed"] = "passed"

    @model_validator(mode="after")
    def counts_cover_every_dataset(self) -> "DatabaseLoadSummary":
        if set(self.row_counts) != set(DATASET_ORDER):
            raise ValueError("row_counts must contain all eight core datasets")
        if any(count < 0 for count in self.row_counts.values()):
            raise ValueError("row counts cannot be negative")
        return self


def _sql_type(column: str) -> str:
    if column in BOOLEAN_COLUMNS or column in INTEGER_COLUMNS:
        return "INTEGER"
    if column in REAL_COLUMNS:
        return "REAL"
    return "TEXT"


def _quote(identifier: str) -> str:
    """Quote a schema identifier; callers only pass project-owned names."""
    return '"' + identifier.replace('"', '""') + '"'


def _create_table_sql(dataset: str) -> str:
    columns = []
    for column in DATASET_COLUMNS[dataset]:
        definition = f"{_quote(column)} {_sql_type(column)}"
        if column in REQUIRED_COLUMNS[dataset]:
            definition += " NOT NULL"
        if column in BOOLEAN_COLUMNS:
            definition += f" CHECK ({_quote(column)} IN (0, 1))"
        columns.append(definition)

    constraints = [
        "PRIMARY KEY (" + ", ".join(_quote(key) for key in PRIMARY_KEYS[dataset]) + ")"
    ]
    for child_column, parent_table, parent_column in REQUIRED_RELATIONSHIPS.get(
        dataset, ()
    ):
        constraints.append(
            f"FOREIGN KEY ({_quote(child_column)}) "
            f"REFERENCES {_quote(parent_table)} ({_quote(parent_column)})"
        )
    if dataset == "loan_monthly_snapshots":
        constraints.append('UNIQUE ("loan_id", "snapshot_date")')
    elif dataset == "investigations":
        constraints.append('UNIQUE ("alert_id")')

    return (
        f"CREATE TABLE {_quote(dataset)} ("
        + ", ".join([*columns, *constraints])
        + ")"
    )


def _preflight_csvs(input_directory: Path) -> None:
    """Check all source files and headers before opening the database."""
    if not input_directory.is_dir():
        raise FileNotFoundError(f"curated CSV directory does not exist: {input_directory}")

    for dataset in DATASET_ORDER:
        path = input_directory / f"{dataset}.csv"
        if not path.is_file():
            raise FileNotFoundError(f"required curated CSV is missing: {path}")
        try:
            header = pd.read_csv(path, nrows=0).columns.tolist()
        except (OSError, pd.errors.ParserError, UnicodeDecodeError) as exc:
            raise DatabaseLoadError(f"could not read CSV header in {path}: {exc}") from exc
        expected = DATASET_COLUMNS[dataset]
        if len(header) != len(set(header)):
            raise DatabaseLoadError(f"CSV has duplicate column names: {path}")
        if set(header) != set(expected):
            missing = sorted(set(expected) - set(header))
            extra = sorted(set(header) - set(expected))
            raise DatabaseLoadError(
                f"columns in {path} do not match the dataset schema "
                f"(missing={missing}, extra={extra})"
            )


def _python_value(value: object) -> object:
    """Convert Pandas/NumPy scalars and missing values for sqlite3."""
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        value = value.item()
    if isinstance(value, bool):
        return int(value)
    return value


def _insert_dataset(
    connection: sqlite3.Connection,
    dataset: str,
    input_directory: Path,
) -> int:
    path = input_directory / f"{dataset}.csv"
    try:
        frame = pd.read_csv(path)
    except (OSError, pd.errors.ParserError, UnicodeDecodeError) as exc:
        raise DatabaseLoadError(f"could not read curated CSV {path}: {exc}") from exc

    expected = DATASET_COLUMNS[dataset]
    if frame.columns.duplicated().any() or set(frame.columns) != set(expected):
        raise DatabaseLoadError(f"CSV schema changed after preflight: {path}")
    frame = frame.loc[:, expected]

    placeholders = ", ".join("?" for _ in expected)
    column_names = ", ".join(_quote(column) for column in expected)
    sql = f"INSERT INTO {_quote(dataset)} ({column_names}) VALUES ({placeholders})"
    rows = (
        tuple(_python_value(value) for value in row)
        for row in frame.itertuples(index=False, name=None)
    )
    try:
        connection.executemany(sql, rows)
    except sqlite3.IntegrityError as exc:
        raise DatabaseLoadError(
            f"integrity constraint failed while loading {dataset}: {exc}"
        ) from exc
    return len(frame)


def _check_loaded_database(
    connection: sqlite3.Connection,
    expected_counts: dict[str, int],
) -> dict[str, int]:
    actual_counts = {
        dataset: int(
            connection.execute(f"SELECT COUNT(*) FROM {_quote(dataset)}").fetchone()[0]
        )
        for dataset in DATASET_ORDER
    }
    if actual_counts != expected_counts:
        raise DatabaseLoadError(
            f"loaded row counts differ from CSV counts: "
            f"expected={expected_counts}, actual={actual_counts}"
        )

    foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
    if foreign_key_errors:
        raise DatabaseLoadError(
            f"SQLite found foreign-key violations after load: {foreign_key_errors[:5]}"
        )

    mismatched_alert_customers = connection.execute(
        """
        SELECT COUNT(*)
        FROM alerts AS a
        JOIN transactions AS t ON t.transaction_id = a.transaction_id
        WHERE a.customer_id != t.customer_id
        """
    ).fetchone()[0]
    if mismatched_alert_customers:
        raise DatabaseLoadError(
            f"{mismatched_alert_customers} alert(s) refer to a different customer "
            "than their triggering transaction"
        )

    integrity_result = connection.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity_result != "ok":
        raise DatabaseLoadError(f"SQLite integrity check failed: {integrity_result}")
    return actual_counts


def load_curated_csvs(request: DatabaseLoadRequest) -> DatabaseLoadSummary:
    """Replace the database contents with all eight curated CSV datasets.

    The schema replacement and inserts happen in one SQLite transaction. If
    any row or post-load check fails, SQLite rolls back to the previous
    database contents.
    """
    if not isinstance(request, DatabaseLoadRequest):
        raise TypeError("request must be a DatabaseLoadRequest instance")

    _preflight_csvs(request.input_directory)
    request.database_path.parent.mkdir(parents=True, exist_ok=True)
    database_preexisted = request.database_path.exists()
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(request.database_path, timeout=30)
        connection.execute("PRAGMA foreign_keys = ON")
        if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise DatabaseLoadError("SQLite foreign-key enforcement could not be enabled")

        existing_tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        unexpected_tables = existing_tables - set(DATASET_ORDER)
        if unexpected_tables:
            raise DatabaseLoadError(
                "database contains tables not managed by this loader: "
                f"{sorted(unexpected_tables)}"
            )

        connection.execute("BEGIN IMMEDIATE")
        for dataset in reversed(DATASET_ORDER):
            connection.execute(f"DROP TABLE IF EXISTS {_quote(dataset)}")
        for dataset in DATASET_ORDER:
            connection.execute(_create_table_sql(dataset))

        expected_counts = {
            dataset: _insert_dataset(connection, dataset, request.input_directory)
            for dataset in DATASET_ORDER
        }
        actual_counts = _check_loaded_database(connection, expected_counts)
        connection.commit()
    except Exception as exc:
        if connection is not None and connection.in_transaction:
            connection.rollback()
        if connection is not None:
            connection.close()
            connection = None
        if not database_preexisted and request.database_path.exists():
            request.database_path.unlink()
        if isinstance(exc, (DatabaseLoadError, FileNotFoundError, TypeError, ValueError)):
            raise
        if isinstance(exc, (sqlite3.Error, OSError)):
            raise DatabaseLoadError(f"could not load SQLite database: {exc}") from exc
        raise
    finally:
        if connection is not None:
            connection.close()

    logger.info(
        "Loaded curated datasets into %s: %s",
        request.database_path,
        actual_counts,
    )
    return DatabaseLoadSummary(
        database_path=request.database_path,
        row_counts=actual_counts,
    )
