# Generator acceptance checklist

These checks are the completion gate before moving on to database and analytics work. A box is checked only after the pipeline produces evidence that the check passes.

- [x] All eight raw CSVs and all eight curated CSVs are generated.
- [x] Fixed and approximate record-count targets are reported and checked; alerts include every rule match, and investigation counts follow the configured rate and closed share.
- [x] Curated primary keys are present and unique.
- [x] Curated foreign keys all point to existing parent records.
- [x] Repayments, snapshots, days past due, and default labels reconcile.
- [x] Normal and deliberately unusual transaction scenarios are present in the configured proportions.
- [x] Every generated alert is linked to a rule that actually triggered.
- [x] Investigation selection, closure status, and dates reconcile to the alerts.
- [x] All four raw data-quality defects are detectable.
- [x] Curated datasets pass the required integrity checks.
- [x] Re-running with seed 42 reproduces the same outputs.
- [ ] The data dictionary, generation guide, and validation reports are produced and documented.

## Current alert-stage result

The current generated files were checked with the validation pipeline. With
seed 42, the configured rules create 14,130 alerts, and all rule matches are
retained. The configured 70% investigation rate and 80% closed share produce
9,891 investigations: 7,913 closed and 1,978 open or in progress. The alert
count is an observed rule-evaluation result, not a target quota. See
`data/reports/validation_report.json` and `data/reports/generation_summary.json`
for the report from the latest local run.

## Required generation order

The numbered order follows the relationships between the datasets. Later data depends on earlier records.

```text
Customers
   ↓
Loans
   ↓
Repayments
   ↓
Loan monthly snapshots
   ↓
Transactions
   ↓
Monitoring rules
   ↓
Alerts
   ↓
Investigations
```

The arrows mean “generate this after the item above, because it needs that data.” For example, a repayment needs an existing loan, and an investigation needs an existing alert.
