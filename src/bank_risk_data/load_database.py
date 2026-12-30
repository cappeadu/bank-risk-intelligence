"""Command-line entry point for loading curated CSVs into SQLite."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from bank_risk_data.database import (
    DatabaseLoadError,
    DatabaseLoadRequest,
    load_curated_csvs,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Load the eight curated synthetic datasets into SQLite."
    )
    parser.add_argument(
        "--input-dir",
        default="data/processed",
        help="folder containing the eight curated CSV files (default: data/processed)",
    )
    parser.add_argument(
        "--database",
        default="data/banking_risk.sqlite3",
        help="SQLite output path (default: data/banking_risk.sqlite3)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        summary = load_curated_csvs(
            DatabaseLoadRequest(
                input_directory=args.input_dir,
                database_path=args.database,
            )
        )
    except (DatabaseLoadError, OSError, ValueError, TypeError) as exc:
        print(f"Database load failed: {exc}", file=sys.stderr)
        return 1

    print(f"Database loaded: {summary.database_path}")
    for dataset, count in summary.row_counts.items():
        print(f"  {dataset}: {count:,} rows")
    print("  foreign keys and database integrity: passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
