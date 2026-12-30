# Load curated data into SQLite

This stage takes the eight curated CSV files from the synthetic-data stage and
loads them into one local SQLite database. It does not regenerate or edit the
CSV files.

## What is created

```text
data/processed/*.csv
        ↓
SQLite loader checks file names and columns
        ↓
data/banking_risk.sqlite3
        ├── customers
        ├── loans
        ├── repayments
        ├── loan_monthly_snapshots
        ├── transactions
        ├── monitoring_rules
        ├── alerts
        └── investigations
```

The database keeps the CSV column names. Each table has a primary key and the
documented foreign keys. It also checks that a loan has at most one snapshot
per month and an alert has at most one investigation. `account_id` remains a
text reference; there is no separate accounts dataset to link it to.

The loader uses Python’s built-in `sqlite3` module, so no database server or
extra database package is needed. Dates and timestamps are kept as their
ISO-formatted CSV text. GBP values are stored as SQLite `REAL` numbers to keep
this demonstration straightforward. SQLite floating-point values are
approximate, so this database is not an accounting system and should not be
used for real financial calculations.

## Run the load

From the repository root, run:

```powershell
uv run python -m bank_risk_data.load_database
```

The defaults read `data/processed/` and write `data/banking_risk.sqlite3`.
To use another location:

```powershell
uv run python -m bank_risk_data.load_database --input-dir data/processed --database path/to/example.sqlite3
```

On success, the command prints each table’s actual row count and confirms the
foreign-key and SQLite integrity checks passed. It stops with an error if a
CSV is missing, a header does not match the generated dataset schema, a key
constraint fails, or a post-load integrity check fails.

## Repeat runs and failures

Each successful run replaces the eight managed tables with the current
curated CSV contents. This makes the command repeatable instead of appending
duplicate rows. The table replacement, inserts, and checks happen in one
SQLite transaction. If a load fails, the transaction is rolled back; an
existing valid database remains in place.

Only these eight tables are managed by the loader. If the target database
already contains other user-created tables, the loader stops rather than
silently replacing or keeping an unexpected database layout.

## Verify the database

Run the focused database tests:

```powershell
uv run pytest -q tests/database/test_database.py
```

Run the full project test suite:

```powershell
uv run pytest -q
```

The database test cases check table creation, row counts, boolean conversion,
foreign-key enforcement, repeat-run replacement, rollback after an invalid
reference, duplicate loan/month snapshots, and missing input files.

To inspect a table from Python:

```powershell
uv run python -i
```

```python
import sqlite3

connection = sqlite3.connect("data/banking_risk.sqlite3")
connection.execute("PRAGMA foreign_keys = ON")
print(connection.execute("SELECT COUNT(*) FROM alerts").fetchone())
connection.close()
```

SQLite foreign-key enforcement is enabled separately on each connection, so
turn it on when opening the database from another script. This example only
counts rows; the next stage will add and explain the business-analysis SQL.

## Module responsibilities

- `database.py` validates paths and CSV headers, creates the schema, loads the
  tables transactionally, and returns a Pydantic summary.
- `load_database.py` provides the command-line entry point and prints the
  summary.
- `tests/database/test_database.py` checks the loader behavior with small
  temporary datasets.

The generated database is a local output file and is ignored by Git, like the
generated CSV files.
