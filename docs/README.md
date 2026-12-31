# Synthetic data generator documentation

This folder explains the project’s finish line, what the synthetic data
means, how to generate it, and what the generator assumes. If you are new,
start with the project scope guide, then use the data dictionary and
generation guide as references:

- [Project scope and questions](project-scope-and-questions.md): the version 1 finish line, database questions to answer, ML data path, and optional future additions.
- [SQLite database loading](database-loading.md): how to load the eight curated CSVs, the database constraints, repeat-run behavior, and test commands.
- [SQL analysis queries](sql-analysis.md): saved read-only questions, how they are grouped, exact commands for running them, and what their results mean.
- [Credit-risk baseline experiment](credit-risk-baseline.md): the 12-month default target, time-based split, simple model comparison, MLflow tracking, and run commands.
- [Local alert review app](review-app.md): how to start the read-only alert queue, inspect linked evidence, and review related loan history.
- [Data dictionary](data-dictionary.md): every column in the eight core datasets and how the records connect.
- [Generation guide](generation-guide.md): prerequisites, exact `uv` commands, output folders, and how to run the pipeline.
- [Assumptions and limitations](assumptions-and-limitations.md): fixed settings, demonstration defaults, accepted count differences, cleaning choices, and plain-language terminology.
- [Loan repayments and monthly history](loan-history.md): repayment outcomes, snapshot logic, derived default fields, and the accepted repayment-count difference.
- [Transactions and monitoring rules](transactions-and-monitoring.md): transaction fields, synthetic scenario defaults, rule catalogue, terminology, and interactive `uv` commands.
- [Alerts and investigations](alerts-and-investigations.md): how rule matches become linked alerts and investigations, plus the investigation workflow defaults.
- [Raw and curated data](raw-and-curated-data.md): how configured defects are added, what curation changes, where files and validation reports are written, and how to run this stage.

The [acceptance checklist](acceptance-checklist.md) records the project-wide completion checks and required dataset generation order.

All generated records are fictional. Generated CSVs and reports are kept out of Git by the project `.gitignore`; the folders remain in the repository so the output locations are clear.
