# SQL analysis queries

This stage adds a small set of saved questions for the synthetic SQLite
database. Each question is a plain `.sql` file, grouped by the subject it
helps review. This keeps the query logic visible and easy to change without
mixing it into database loading or future app code.

## How the pieces fit

```mermaid
flowchart LR
    A[Curated CSV files] --> B[SQLite database]
    B --> C[Saved SQL files in sql/]
    C --> D[Read-only Python query runner]
    D --> E[Results printed in the terminal]
```

The runner opens the database in read-only mode and only permits query
operations. It does not create or update tables. Query parameters such as a
loan ID or alert ID are passed separately from the SQL text.

## Where to find the queries

| Folder | Questions answered |
| --- | --- |
| `sql/data_quality/` | How many rows are in each of the eight core tables? |
| `sql/credit_risk/` | How many loans defaulted by product? What were repayment outcomes? What is one loan's month-end history? |
| `sql/transaction_monitoring/` | How many alerts matched each rule or month? Which transactions matched multiple rules? Which customers have several alerts? |
| `sql/investigations/` | How many alerts have investigations, and what are their statuses? |
| `sql/case_review/` | Which recent alert IDs can be reviewed? What linked customer, transaction, rule, and loan context belongs to one alert? |

The default counts and alert totals describe this generated dataset only.
They are not real bank performance measures. A monitoring alert means that a
configured synthetic rule matched; it does not establish fraud or wrongdoing.

## Run a query

Run commands from the repository root. The database must already exist; if
needed, generate and load the data first using the commands in the
[generation guide](generation-guide.md) and
[database loading guide](database-loading.md).

Show the number of rows in each table:

```powershell
uv run python -m bank_risk_data.query_runner sql/data_quality/table_row_counts.sql
```

Show default counts by loan product:

```powershell
uv run python -m bank_risk_data.query_runner sql/credit_risk/defaults_by_product.sql
```

Show one loan's month-end history. Replace `L000001` with a loan ID from your
database:

```powershell
uv run python -m bank_risk_data.query_runner sql/credit_risk/loan_monthly_history.sql --param loan_id=L000001
```

Find alert IDs, then view the linked evidence for one of them:

```powershell
uv run python -m bank_risk_data.query_runner sql/case_review/alert_ids_for_review.sql
uv run python -m bank_risk_data.query_runner sql/case_review/alert_evidence_packet.sql --param alert_id=ALERT0014130
```

`ALERT0014130` is one ID in the default generated dataset; use a value
returned by the first query if you regenerate or change the data. You may
provide more than one `--param name=value` when a query needs multiple named values.
The terminal shows a table and the number of returned rows. A query with no
matching records prints `No rows returned.`

## What the queries help you learn

- **Default rate by product** groups loans by product and counts the existing
  derived `default_flag`. It does not predict future default.
- **Repayment outcomes** summarises scheduled and paid amounts by recorded
  repayment status. These totals should be read with the synthetic repayment
  rules in the [loan history guide](loan-history.md).
- **Month-end loan history** shows the stored balance, days past due, arrears,
  and status values for one loan over time.
- **Alerts by rule and month** makes it possible to see which configured
  monitoring rules matched and when.
- **Multiple rules per transaction** finds cases where one transaction
  produced more than one alert. This is allowed by the project design.
- **Customers with multiple alerts** identifies records that may need a
  closer review; it is not a customer-level accusation or risk decision.
- **Investigation coverage and status** describes the generated links from
  alerts to investigations and the stored investigation statuses.
- **Alert evidence packet** joins one alert to its customer, transaction,
  rule, and counts of that customer's loans and defaulted loans. It does not
  combine those facts into an unexplained risk score.

## Terminology

- **SQL**: a language used to ask questions of tables in a database.
- **Query**: one saved SQL question, stored here as a `.sql` file.
- **Read-only**: the runner can read records but is prevented from changing
  the database.
- **Named parameter**: a value supplied separately to a query, such as
  `:alert_id` in a query and `--param alert_id=A000001` on the command line.
- **Default rate**: the number of loans marked as default divided by the
  number of loans in the group. Here it reflects the synthetic labels already
  generated from loan history.

## Tests

The query tests build a small temporary SQLite database, run every saved query
against it, check representative linked results, and confirm that the runner
rejects a write statement. They do not depend on the large generated CSVs or
the ignored local database file.

Run the focused tests with:

```powershell
uv run pytest tests/analytics/test_query_runner.py -q
```

Run all project tests with `uv run pytest -q`.
