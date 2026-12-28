# Synthetic data generator documentation

This folder will explain how the Stage 1 synthetic datasets are specified, generated, cleaned, and checked. The documentation is being completed alongside the generator so its run commands and explanations match the working implementation.

Planned guides:

- The eight datasets, their fields, and the agreed generation assumptions.
- A flowchart showing how customer and loan data lead to alerts and investigations.
- Plain-language explanations of technical terms used in the specification.
- How to install project dependencies and run the generator and tests with `uv`.
- How raw defects are handled and how to read the generated reports.

All generated records are fictional. Generated CSVs and reports are kept out of Git by the project `.gitignore`; the folders remain in the repository so the output locations are clear.
