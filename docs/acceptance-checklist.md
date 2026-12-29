# Generator acceptance checklist

These checks are the completion gate before moving on to database and analytics work. A box is checked only after the pipeline produces evidence that the check passes.

- [ ] All eight raw CSVs and all eight curated CSVs are generated.
- [ ] Fixed and approximate record-count targets are reported and checked; alerts include every rule match, and investigation counts follow the configured rate and closed share.
- [ ] Curated primary keys are present and unique.
- [ ] Curated foreign keys all point to existing parent records.
- [ ] Repayments, snapshots, days past due, and default labels reconcile.
- [ ] Normal and deliberately unusual transaction scenarios are present in the configured proportions.
- [x] Every generated alert is linked to a rule that actually triggered.
- [ ] Investigation selection, closure status, and dates reconcile to the alerts.
- [ ] All four raw data-quality defects are detectable.
- [ ] Curated datasets pass the required integrity checks.
- [ ] Re-running with seed 42 reproduces the same outputs.
- [ ] The data dictionary, generation guide, and validation reports are produced and documented.

## Current alert-stage result

The alert and investigation functions are implemented and tested. With seed 42,
the configured rules create 14,270 alerts, and all rule matches are retained.
The configured 70% investigation rate and 80% closed share produce 9,989
investigations: 7,991 closed and 1,998 open or in progress. The reported alert
count is an observed output, not a target quota.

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
