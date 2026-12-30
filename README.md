# Banking Risk & Financial Crime Intelligence Platform

An educational project to explore how data engineering, analytics, machine learning and AI assistance can support banking risk and financial crime analysts.

## The problem

Bank analysts often need to piece together customer and account details, loan history, transactions, alerts, investigation notes and policy guidance from separate places. That makes it harder to understand why an alert was raised and what evidence should be reviewed.

This project aims to bring that information into one analyst workspace. It is designed to help an analyst review a customer’s context, understand unusual activity, find relevant policy guidance and prepare an evidence-based investigation draft.

## What we are building

The planned workspace will bring together:

- **Customer risk information:** customer profiles, account activity, loans, repayments and explainable risk indicators.
- **Transaction monitoring:** understandable rules first, followed by experiments with anomaly detection to highlight unusual patterns.
- **Investigation review:** alert details, related records, analyst notes and review outcomes.
- **Policy search:** relevant passages from fictional bank policies and carefully sourced public guidance, shown with references.
- **Draft investigation summaries:** AI-assisted drafts that point to retrieved evidence and identify uncertainty for an analyst to check.

Credit risk and financial crime are different problems in this project. For example, missed loan repayments do not by themselves mean financial crime, and an unusual transaction is not proof of fraud. The project keeps those analytical goals separate.

## How the pieces fit together

We will generate linked synthetic banking data, store structured records for analysis, and use Python and SQL for data checks and business analysis. Rules and later machine learning experiments will identify patterns for review. An API will provide controlled access to customer, loan, transaction and alert information. The analyst interface will bring this information together with policy search and, later, AI-assisted drafts.

The language model is an assistant around the data and documents, not the transaction-monitoring engine. It should use information retrieved through the application and distinguish recorded evidence from its interpretation.

## Human review and data safety

This is a learning and demonstration project, not a live banking decision system. It will use synthetic UK retail-bank data only; no real customer or former-employer data should be used. The agreed synthetic dataset covers January 2024 through December 2025, uses GBP, and has a reproducibility seed of 42. Its record counts are generation targets, not claims about a real bank.

The application can help an analyst investigate and document an alert. It will not autonomously accuse a customer of fraud, freeze an account or submit a suspicious activity report. An authorised person reviews the evidence and makes those decisions.

## Project finish line

The synthetic data generator is complete, and the curated CSVs can now be loaded into a local SQLite database. The planned first useful version is deliberately bounded: answer a defined set of SQL questions, run one baseline credit-risk experiment using data queried from the database, and build a small local alert-review interface. The project is done when those pieces work together and their results and limits are documented. Anomaly models, policy search, an LLM, an API, and hosted deployment are optional additions after that finish line.

See [Project scope, finish line, and questions to answer](docs/project-scope-and-questions.md) for the proposed work, example business questions, tool choices, and completion checklist. Follow the [SQLite database loading guide](docs/database-loading.md) to load the current curated datasets. The credit-risk target is loan default, defined for this project as 90 or more days past due. Any future transaction anomaly score will indicate unusualness for review; it will not be presented as a fraud probability.

## Learning goals

By building this project, the goal is to practise relational data design, synthetic data generation, SQL analysis, machine learning evaluation, API development, document retrieval, controlled AI tool use, human review and deployment. The aim is to understand how the parts fit together, not just to produce a model endpoint.

## Stage 1: synthetic data generator

The first implementation stage creates eight related synthetic banking datasets. The beginner-friendly [documentation index](docs/README.md) links to the [data dictionary](docs/data-dictionary.md), [generation guide](docs/generation-guide.md), [assumptions and limitations](docs/assumptions-and-limitations.md), and the detailed stage guides. The project uses `uv` to manage Python dependencies and run the generator.

The stage guides explain [transactions and monitoring rules](docs/transactions-and-monitoring.md), [alerts and investigations](docs/alerts-and-investigations.md), and [raw and curated data](docs/raw-and-curated-data.md), including how to run the in-memory generators, apply deliberate defects, and find the generated files.
