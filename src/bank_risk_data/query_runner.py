"""Run saved, read-only SQL analysis queries against the SQLite database."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class QueryExecutionError(RuntimeError):
    """Raised when a saved SQL query cannot be run safely."""


class SqlQueryRequest(BaseModel):
    """Validated paths and named values for one saved SQL query."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    database_path: Path = Path("data/banking_risk.sqlite3")
    query_path: Path
    parameters: dict[str, Any] = Field(default_factory=dict)

    @field_validator("query_path")
    @classmethod
    def query_must_be_sql_file(cls, value: Path) -> Path:
        if value.suffix.lower() != ".sql":
            raise ValueError("query_path must point to a .sql file")
        return value


class SqlQueryResult(BaseModel):
    """Column names and rows returned by a saved SQL query."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    query_name: str
    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]


def _read_only_authorizer(
    action: int,
    _argument_one: str | None,
    _argument_two: str | None,
    _database_name: str | None,
    _trigger_name: str | None,
) -> int:
    """Allow only query operations, even if a saved file contains other SQL."""
    allowed_actions = {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
    }
    recursive_action = getattr(sqlite3, "SQLITE_RECURSIVE", None)
    if recursive_action is not None:
        allowed_actions.add(recursive_action)
    return sqlite3.SQLITE_OK if action in allowed_actions else sqlite3.SQLITE_DENY


def execute_sql_query(request: SqlQueryRequest) -> SqlQueryResult:
    """Execute one saved SELECT query without permitting database changes."""
    if not isinstance(request, SqlQueryRequest):
        raise TypeError("request must be a SqlQueryRequest instance")
    if not request.database_path.is_file():
        raise FileNotFoundError(
            f"SQLite database does not exist: {request.database_path}"
        )
    if not request.query_path.is_file():
        raise FileNotFoundError(f"SQL query file does not exist: {request.query_path}")

    try:
        sql = request.query_path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError) as exc:
        raise QueryExecutionError(
            f"could not read SQL query {request.query_path}: {exc}"
        ) from exc
    if not sql:
        raise QueryExecutionError(f"SQL query file is empty: {request.query_path}")

    connection: sqlite3.Connection | None = None
    try:
        database_uri = request.database_path.resolve().as_uri() + "?mode=ro"
        connection = sqlite3.connect(database_uri, uri=True, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.set_authorizer(_read_only_authorizer)
        cursor = connection.execute(sql, request.parameters)
        columns = tuple(column[0] for column in (cursor.description or ()))
        rows = tuple(tuple(row) for row in cursor.fetchall())
    except sqlite3.Error as exc:
        raise QueryExecutionError(
            f"could not execute {request.query_path.name}: {exc}"
        ) from exc
    finally:
        if connection is not None:
            connection.close()

    return SqlQueryResult(
        query_name=request.query_path.name,
        columns=columns,
        rows=rows,
    )


def _parse_parameters(values: Sequence[str]) -> dict[str, str]:
    parameters: dict[str, str] = {}
    for value in values:
        key, separator, parameter_value = value.partition("=")
        if not separator or not key:
            raise ValueError(f"parameter must use name=value format: {value!r}")
        if key in parameters:
            raise ValueError(f"parameter was supplied more than once: {key}")
        parameters[key] = parameter_value
    return parameters


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run one saved, read-only SQL analysis query."
    )
    parser.add_argument("query", type=Path, help="path to a saved .sql query")
    parser.add_argument(
        "--database",
        type=Path,
        default=Path("data/banking_risk.sqlite3"),
        help="SQLite database path (default: data/banking_risk.sqlite3)",
    )
    parser.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="named SQL parameter; may be supplied more than once",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        request = SqlQueryRequest(
            database_path=args.database,
            query_path=args.query,
            parameters=_parse_parameters(args.param),
        )
        result = execute_sql_query(request)
    except (QueryExecutionError, OSError, ValueError, TypeError) as exc:
        print(f"SQL query failed: {exc}", file=sys.stderr)
        return 1

    print(f"Query: {result.query_name}")
    if not result.rows:
        print("No rows returned.")
        return 0

    # Keep rendering lightweight; Pandas is already a project dependency.
    import pandas as pd

    print(pd.DataFrame(result.rows, columns=result.columns).to_string(index=False))
    print(f"\n{len(result.rows):,} row(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
