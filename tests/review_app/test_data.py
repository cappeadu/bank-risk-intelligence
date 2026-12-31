from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from bank_risk_data.review_app.data import (
    ReviewDataError,
    ReviewDataSource,
    load_alert_evidence,
    load_alert_queue,
    load_related_loan_history,
)


def _review_database(path: Path) -> None:
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE customers (
                customer_id TEXT PRIMARY KEY,
                customer_segment TEXT,
                risk_rating TEXT,
                customer_status TEXT,
                kyc_status TEXT,
                pep_flag INTEGER
            );
            CREATE TABLE transactions (
                transaction_id TEXT PRIMARY KEY,
                customer_id TEXT,
                transaction_timestamp TEXT,
                transaction_type TEXT,
                transaction_direction TEXT,
                amount REAL,
                currency TEXT,
                channel TEXT,
                counterparty_country TEXT
            );
            CREATE TABLE monitoring_rules (
                rule_id TEXT PRIMARY KEY,
                rule_name TEXT,
                rule_description TEXT
            );
            CREATE TABLE alerts (
                alert_id TEXT PRIMARY KEY,
                customer_id TEXT,
                transaction_id TEXT,
                rule_id TEXT,
                alert_timestamp TEXT,
                alert_category TEXT,
                severity TEXT,
                alert_status TEXT,
                priority_score INTEGER,
                alert_description TEXT
            );
            CREATE TABLE investigations (
                investigation_id TEXT PRIMARY KEY,
                alert_id TEXT,
                investigation_status TEXT
            );
            CREATE TABLE loans (
                loan_id TEXT PRIMARY KEY,
                customer_id TEXT,
                loan_product_type TEXT,
                loan_amount REAL,
                annual_interest_rate REAL,
                loan_term_months INTEGER,
                origination_date TEXT,
                loan_status TEXT,
                outstanding_balance REAL,
                days_past_due INTEGER,
                default_flag INTEGER,
                default_date TEXT
            );
            CREATE TABLE loan_monthly_snapshots (
                snapshot_id TEXT PRIMARY KEY,
                loan_id TEXT,
                snapshot_date TEXT,
                closing_balance REAL,
                days_past_due INTEGER,
                arrears_amount REAL,
                repayment_status TEXT
            );
            INSERT INTO customers VALUES
                ('C001', 'Standard', 'Low', 'Active', 'Complete', 0);
            INSERT INTO transactions VALUES
                ('T001', 'C001', '2025-06-01 12:00:00', 'Transfer', 'Out',
                 125.50, 'GBP', 'Online', 'GB');
            INSERT INTO monitoring_rules VALUES
                ('RULE001', 'Large transfer', 'Transfer exceeds demo threshold.');
            INSERT INTO alerts VALUES
                ('A001', 'C001', 'T001', 'RULE001', '2025-06-01 12:00:00',
                 'value', 'Medium', 'New', 50, 'Synthetic alert description.');
            INSERT INTO investigations VALUES ('I001', 'A001', 'Open');
            INSERT INTO loans VALUES
                ('L001', 'C001', 'Personal', 5000, 0.12, 24,
                 '2025-01-01', 'Current', 2500, 0, 0, NULL);
            INSERT INTO loan_monthly_snapshots VALUES
                ('S001', 'L001', '2025-05-31', 2600, 0, 0, 'Paid');
            """
        )


@pytest.fixture
def review_source(tmp_path: Path) -> ReviewDataSource:
    database_path = tmp_path / "review.sqlite3"
    _review_database(database_path)
    return ReviewDataSource(database_path=database_path)


def test_load_alert_queue_returns_linked_read_only_summary(
    review_source: ReviewDataSource,
) -> None:
    queue = load_alert_queue(review_source)

    assert {
        "alert_id",
        "customer_id",
        "rule_name",
        "investigation_status",
    }.issubset(queue.columns)
    assert queue.iloc[0]["alert_id"] == "A001"
    assert queue.iloc[0]["investigation_status"] == "Open"


def test_load_evidence_and_loan_history_for_selected_customer(
    review_source: ReviewDataSource,
) -> None:
    evidence = load_alert_evidence(review_source, "A001")
    history = load_related_loan_history(review_source, "C001")

    assert evidence.iloc[0]["transaction_id"] == "T001"
    assert evidence.iloc[0]["rule_id"] == "RULE001"
    assert evidence.iloc[0]["customer_status"] == "Active"
    assert history.iloc[0]["loan_id"] == "L001"
    assert history.iloc[0]["snapshot_date"] == "2025-05-31"


def test_alert_id_is_bound_as_a_query_parameter(
    review_source: ReviewDataSource,
) -> None:
    evidence = load_alert_evidence(review_source, "' OR 1=1 --")

    assert evidence.empty


def test_missing_database_is_reported_as_review_data_error(tmp_path: Path) -> None:
    source = ReviewDataSource(database_path=tmp_path / "missing.sqlite3")

    with pytest.raises(ReviewDataError, match="does not exist"):
        load_alert_queue(source)


def test_blank_alert_identifier_is_rejected(review_source: ReviewDataSource) -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        load_alert_evidence(review_source, " ")
