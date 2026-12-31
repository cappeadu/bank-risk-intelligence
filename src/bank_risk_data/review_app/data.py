"""Read alert review evidence from the project's saved read-only SQL queries."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, ConfigDict

from bank_risk_data.query_runner import (
    QueryExecutionError,
    SqlQueryRequest,
    execute_sql_query,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATABASE_PATH = PROJECT_ROOT / "data" / "banking_risk.sqlite3"
DEFAULT_SQL_DIRECTORY = PROJECT_ROOT / "sql" / "case_review"


class ReviewDataError(RuntimeError):
    """Raised when the local review app cannot load its read-only evidence."""


class ReviewDataSource(BaseModel):
    """Validated paths used by the read-only review app."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    database_path: Path = DEFAULT_DATABASE_PATH
    sql_directory: Path = DEFAULT_SQL_DIRECTORY

    @classmethod
    def from_environment(cls) -> "ReviewDataSource":
        """Read the optional database override from the process environment."""
        override = os.getenv("BANK_RISK_DATABASE_PATH")
        return cls(database_path=Path(override) if override else DEFAULT_DATABASE_PATH)


def _query_frame(
    source: ReviewDataSource,
    query_name: str,
    parameters: dict[str, str] | None = None,
) -> pd.DataFrame:
    query_path = source.sql_directory / query_name
    try:
        result = execute_sql_query(
            SqlQueryRequest(
                database_path=source.database_path,
                query_path=query_path,
                parameters=parameters or {},
            )
        )
    except (QueryExecutionError, FileNotFoundError, ValueError) as exc:
        raise ReviewDataError(str(exc)) from exc
    return pd.DataFrame(result.rows, columns=result.columns)


def load_alert_queue(source: ReviewDataSource) -> pd.DataFrame:
    """Return alerts with rule, customer segment, and investigation status."""
    return _query_frame(source, "alert_queue.sql")


def load_alert_evidence(source: ReviewDataSource, alert_id: str) -> pd.DataFrame:
    """Return the selected alert's trigger evidence and customer context."""
    if not alert_id.strip():
        raise ValueError("alert_id must not be empty")
    return _query_frame(
        source,
        "alert_evidence_packet.sql",
        {"alert_id": alert_id},
    )


def load_related_loan_history(
    source: ReviewDataSource, customer_id: str
) -> pd.DataFrame:
    """Return loan contracts and their month-end history for one customer."""
    if not customer_id.strip():
        raise ValueError("customer_id must not be empty")
    return _query_frame(
        source,
        "related_loan_history.sql",
        {"customer_id": customer_id},
    )
