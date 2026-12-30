from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from bank_risk_data.database import (
    DATASET_COLUMNS,
    DATASET_ORDER,
    DatabaseLoadRequest,
    load_curated_csvs,
)
from bank_risk_data.query_runner import (
    QueryExecutionError,
    SqlQueryRequest,
    execute_sql_query,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SQL_DIRECTORY = PROJECT_ROOT / "sql"


def _row(dataset: str, values: dict[str, object]) -> dict[str, object]:
    row = {column: None for column in DATASET_COLUMNS[dataset]}
    row.update(values)
    return row


def _write_query_fixture(directory: Path) -> None:
    records = {
        "customers": [
            _row(
                "customers",
                {
                    "customer_id": "C001",
                    "customer_segment": "retail",
                    "risk_rating": "medium",
                },
            )
        ],
        "loans": [
            _row(
                "loans",
                {
                    "loan_id": "L001",
                    "customer_id": "C001",
                    "loan_product_type": "personal",
                    "default_flag": True,
                },
            )
        ],
        "repayments": [
            _row(
                "repayments",
                {
                    "repayment_id": "R001",
                    "loan_id": "L001",
                    "repayment_status": "paid",
                    "scheduled_amount": 100.0,
                    "amount_paid": 100.0,
                    "days_late": 0,
                },
            )
        ],
        "loan_monthly_snapshots": [
            _row(
                "loan_monthly_snapshots",
                {
                    "snapshot_id": "S001",
                    "loan_id": "L001",
                    "snapshot_date": "2025-12-31",
                    "opening_balance": 100.0,
                    "closing_balance": 90.0,
                    "days_past_due": 0,
                    "arrears_amount": 0.0,
                    "repayment_status": "current",
                    "default_flag": True,
                    "loan_status": "defaulted",
                },
            )
        ],
        "transactions": [
            _row(
                "transactions",
                {
                    "transaction_id": "T001",
                    "customer_id": "C001",
                    "transaction_timestamp": "2025-01-10T11:00:00",
                    "transaction_type": "card_payment",
                    "transaction_direction": "outgoing",
                    "amount": 120.0,
                    "currency": "GBP",
                    "channel": "online",
                    "counterparty_country": "GB",
                },
            )
        ],
        "monitoring_rules": [
            _row(
                "monitoring_rules",
                {
                    "rule_id": rule_id,
                    "rule_name": rule_name,
                    "rule_category": "velocity",
                    "rule_description": f"Description for {rule_name}",
                    "active_flag": True,
                },
            )
            for rule_id, rule_name in (
                ("RULE001", "Repeated activity"),
                ("RULE002", "Unusual amount"),
            )
        ],
        "alerts": [
            _row(
                "alerts",
                {
                    "alert_id": alert_id,
                    "alert_timestamp": timestamp,
                    "customer_id": "C001",
                    "transaction_id": "T001",
                    "rule_id": rule_id,
                    "alert_category": "velocity",
                    "severity": severity,
                    "alert_status": "open",
                    "priority_score": 50,
                    "alert_description": f"Synthetic alert {alert_id}",
                },
            )
            for alert_id, timestamp, rule_id, severity in (
                ("A001", "2025-01-10T11:01:00", "RULE001", "medium"),
                ("A002", "2025-01-10T11:02:00", "RULE002", "high"),
            )
        ],
        "investigations": [
            _row(
                "investigations",
                {
                    "investigation_id": "I001",
                    "alert_id": "A001",
                    "investigation_status": "closed",
                    "outcome": "no_issue_found",
                    "evidence_reviewed": True,
                    "escalation_flag": False,
                },
            )
        ],
    }
    directory.mkdir(parents=True)
    for dataset in DATASET_ORDER:
        pd.DataFrame(records[dataset], columns=DATASET_COLUMNS[dataset]).to_csv(
            directory / f"{dataset}.csv", index=False
        )


@pytest.fixture
def query_database(tmp_path: Path) -> Path:
    processed_directory = tmp_path / "processed"
    database_path = tmp_path / "banking_risk.sqlite3"
    _write_query_fixture(processed_directory)
    load_curated_csvs(
        DatabaseLoadRequest(
            input_directory=processed_directory,
            database_path=database_path,
        )
    )
    return database_path


def test_every_saved_query_runs_against_database_fixture(query_database: Path) -> None:
    query_files = sorted(SQL_DIRECTORY.rglob("*.sql"))
    assert len(query_files) == 11

    for query_path in query_files:
        parameters = {}
        if query_path.name == "loan_monthly_history.sql":
            parameters["loan_id"] = "L001"
        elif query_path.name == "alert_evidence_packet.sql":
            parameters["alert_id"] = "A001"
        result = execute_sql_query(
            SqlQueryRequest(
                database_path=query_database,
                query_path=query_path,
                parameters=parameters,
            )
        )
        assert result.columns
        assert result.query_name == query_path.name


def test_business_queries_return_expected_linked_results(query_database: Path) -> None:
    defaults = execute_sql_query(
        SqlQueryRequest(
            database_path=query_database,
            query_path=SQL_DIRECTORY / "credit_risk" / "defaults_by_product.sql",
        )
    )
    assert defaults.rows[0][0:3] == ("personal", 1, 1)

    multiple_rules = execute_sql_query(
        SqlQueryRequest(
            database_path=query_database,
            query_path=(
                SQL_DIRECTORY
                / "transaction_monitoring"
                / "multiple_rules_per_transaction.sql"
            ),
        )
    )
    assert multiple_rules.rows[0][0] == "T001"
    assert "C001" in multiple_rules.rows[0]
    assert 2 in multiple_rules.rows[0]

    evidence = execute_sql_query(
        SqlQueryRequest(
            database_path=query_database,
            query_path=SQL_DIRECTORY / "case_review" / "alert_evidence_packet.sql",
            parameters={"alert_id": "A001"},
        )
    )
    assert evidence.rows[0][0] == "A001"
    assert evidence.rows[0][7] == "C001"
    assert evidence.rows[0][-2:] == (1, 1)


def test_runner_rejects_write_query_and_database_stays_unchanged(
    query_database: Path, tmp_path: Path
) -> None:
    write_query = tmp_path / "write.sql"
    write_query.write_text("DELETE FROM customers;", encoding="utf-8")

    with pytest.raises(QueryExecutionError, match="not authorized"):
        execute_sql_query(
            SqlQueryRequest(database_path=query_database, query_path=write_query)
        )

    with sqlite3.connect(query_database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM customers").fetchone() == (1,)


def test_runner_reports_missing_named_parameter(query_database: Path) -> None:
    with pytest.raises(QueryExecutionError, match="binding parameter"):
        execute_sql_query(
            SqlQueryRequest(
                database_path=query_database,
                query_path=SQL_DIRECTORY / "credit_risk" / "loan_monthly_history.sql",
            )
        )
