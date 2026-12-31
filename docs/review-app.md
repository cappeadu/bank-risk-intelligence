# Local alert review app

## What it does

The review app puts one synthetic alert and its linked evidence on one screen.
It helps a reader practise following the evidence behind an alert:

```text
SQLite database
      ↓ saved, read-only SQL
Alert queue → selected alert → transaction + rule + customer → loan history
```

The app is for inspection. It does not change alerts, investigations, or
customer records. Its records are synthetic and its displayed risk fields are
demonstration values, not real bank policy or a decision about a person.

## Start the app

First create and load the synthetic data as described in the
[generation guide](generation-guide.md) and
[SQLite loading guide](database-loading.md). Then, from the project root:

```powershell
uv sync
uv run streamlit run src/bank_risk_data/review_app/app.py
```

Streamlit prints a local address in the terminal. Open that address in a
browser. Stop the app with `Ctrl+C` in the terminal.

The app uses `data/banking_risk.sqlite3` by default. To use another database
in PowerShell, set the path before starting Streamlit:

```powershell
$env:BANK_RISK_DATABASE_PATH = "C:\path\to\banking_risk.sqlite3"
uv run streamlit run src/bank_risk_data/review_app/app.py
```

The variable applies to that PowerShell session. Close or clear it when you
want to return to the default database:

```powershell
Remove-Item Env:BANK_RISK_DATABASE_PATH
```

## What the screen shows

1. **Alert queue** — alert ID, time, category, severity, status, priority,
   customer segment, triggering rule name, and investigation status.
2. **Filters** — narrow the queue by severity and investigation presence or
   status. Select an alert ID to inspect it.
3. **Alert evidence** — linked customer context, triggering transaction, and
   the rule description associated with that alert.
4. **Related loan history** — the selected customer's loan contracts and
   month-end snapshots, including balances, arrears, and days past due.

Each section comes from a saved query under `sql/case_review/`. The app uses
the project's existing query runner, which opens SQLite in read-only mode and
binds selected IDs as SQL parameters.

## Run its focused tests

```powershell
uv run pytest tests/review_app -q
```

These tests use a tiny temporary SQLite database. They check that queue rows
and evidence join correctly, loan history is linked to the selected customer,
selected IDs are treated as values rather than SQL, and a missing database
produces a useful error.

## Limits

- The app is a local single-user learning tool. It has no sign-in, role
  controls, audit trail, or case-editing workflow.
- It displays the data in the local SQLite database; reload or regenerate the
  database if the source CSVs change.
- “Related loans” means loans linked to the alert's customer ID. It does not
  claim those loans caused or explain the transaction alert.
- Synthetic rule matches and investigation outcomes do not represent real
  financial crime findings.
