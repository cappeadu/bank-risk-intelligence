# Synthetic data generator documentation

This folder explains how the synthetic datasets are specified, generated, cleaned, and checked. Each stage guide is written alongside its implementation so the run commands and explanations match the code.

Planned guides:

- [Loan repayments and monthly history](loan-history.md): repayment outcomes, snapshot logic, derived default fields, and the current repayment-count question.
- [Transactions and monitoring rules](transactions-and-monitoring.md): transaction fields, synthetic scenario defaults, rule catalogue, terminology, and interactive `uv` commands.
- [Alerts and investigations](alerts-and-investigations.md): how rule matches become linked alerts and investigations, the investigation workflow defaults, and the alert-count mismatch found with seed 42.
- [Raw and curated data](raw-and-curated-data.md): how configured defects are added, what curation changes, where files and validation reports are written, and how to run this stage.
- The eight datasets, their fields, and the agreed generation assumptions.
- A flowchart showing how customer and loan data lead to alerts and investigations.
- Plain-language explanations of technical terms used in the specification.
- How to install project dependencies and run the generator and tests with `uv`.
- How raw defects are handled and how to read the generated reports.

The [acceptance checklist](acceptance-checklist.md) records the project-wide completion checks and required dataset generation order.

All generated records are fictional. Generated CSVs and reports are kept out of Git by the project `.gitignore`; the folders remain in the repository so the output locations are clear.
