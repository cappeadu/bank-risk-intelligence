# Generator acceptance checklist

These checks are the completion gate before moving on to database and analytics work. A box is checked only after the pipeline produces evidence that the check passes.

- [ ] All eight raw CSVs and all eight curated CSVs are generated.
- [ ] Exact and approximate record-count targets are reported and checked.
- [ ] Curated primary keys are present and unique.
- [ ] Curated foreign keys all point to existing parent records.
- [ ] Repayments, snapshots, days past due, and default labels reconcile.
- [ ] Normal and deliberately unusual transaction scenarios are present in the configured proportions.
- [ ] Every alert is linked to a rule that actually triggered.
- [ ] Investigation selection, closure status, and dates reconcile to the alerts.
- [ ] All four raw data-quality defects are detectable.
- [ ] Curated datasets pass the required integrity checks.
- [ ] Re-running with seed 42 reproduces the same outputs.
- [ ] The data dictionary, generation guide, and validation reports are produced and documented.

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
