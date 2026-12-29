# Synthetic data generator documentation

This folder explains how the synthetic datasets are specified, generated, cleaned, and checked. The documentation is being completed alongside the generator so its run commands and explanations match the working implementation.

Planned guides:

- [Loan repayments and monthly history](loan-history.md): repayment outcomes, snapshot logic, derived default fields, and the current repayment-count question.
- [Transactions and monitoring rules](transactions-and-monitoring.md): transaction fields, synthetic scenario defaults, rule catalogue, terminology, and interactive `uv` commands.
- The eight datasets, their fields, and the agreed generation assumptions.
- A flowchart showing how customer and loan data lead to alerts and investigations.
- Plain-language explanations of technical terms used in the specification.
- How to install project dependencies and run the generator and tests with `uv`.
- How raw defects are handled and how to read the generated reports.

The [acceptance checklist](acceptance-checklist.md) records the project-wide completion checks and required dataset generation order.

All generated records are fictional. Generated CSVs and reports are kept out of Git by the project `.gitignore`; the folders remain in the repository so the output locations are clear.
