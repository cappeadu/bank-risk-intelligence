# Project scope, finish line, and questions to answer

This guide defines a practical finish line for the Banking Risk & Financial
Crime Intelligence Platform. The aim is a small local demonstration that
helps a reviewer find and understand risk signals. It is not a live bank
system and it does not decide whether a customer has done anything wrong.

## What problems the project explores

| Problem | What the project does | What the result means |
| --- | --- | --- |
| Loan default risk | Uses repayment and month-end history to identify loans that are late or have reached the project’s 90-days-past-due default threshold. A small baseline model can estimate which loans may default, using information available before the prediction date. | A practice credit-risk signal based on synthetic data. It is not a lending decision. |
| Transaction activity needing review | Evaluates transactions against the 15 configured monitoring rules and keeps every rule match as an alert. | A rule matched a pattern. It does not prove fraud or money laundering. |
| Scattered evidence | Connects alerts to transactions, customers, rules, and relevant loan context so a reviewer can inspect related records together. | A more understandable review trail for the synthetic case. |
| Data quality | Demonstrates how missing values, duplicate transactions, and invalid references are reported and handled. | Known data limitations remain visible instead of being silently hidden. |

Credit risk and financial crime remain separate analysis areas. A missed loan
payment is not itself a financial-crime signal, and an unusual transaction is
not itself a credit-default signal.

## Recommended finish line for version 1

Version 1 is complete when the local project can take the curated synthetic
files through this short workflow:

```mermaid
flowchart LR
    A[Curated CSV files] --> B[SQLite database]
    B --> C[SQL questions and summaries]
    B --> D[Credit model data query]
    D --> E[Baseline credit-risk experiment]
    C --> F[Small local review app]
    E --> F
    F --> G[Person reviews linked evidence]
```

The synthetic generator is already complete. The remaining version 1 work is:

1. **Load the curated datasets into SQLite.** Create one table per core
   dataset, keep the IDs and relationships, and check that loading the files
   preserves the expected row counts and references.
2. **Answer a useful set of business questions with SQL.** The first bounded
   set of saved queries is implemented and explained in the
   [SQL analysis guide](sql-analysis.md). Their results are for this
   generated dataset, not claims about a real bank.
3. **Run one credit-risk baseline experiment.** The
   [baseline experiment](credit-risk-baseline.md) reads training rows from the
   database with a saved SQL query, compares a prior-only reference with
   logistic regression, uses a held-out later-period test set, and records
   both runs with local MLflow tracking. It is included to practise ML
   engineering; it is not a production model.
4. **Build one small local review app.** Show an alert queue and a selected
   alert’s triggering rule, transaction, customer context, and relevant loan
   history. Use it to inspect records, not to approve, accuse, freeze, or file
   anything.
5. **Document and test the end-to-end run.** A reader can regenerate data,
   load the database, run the SQL/model steps, open the app, and understand
   the limits of the results.

The app can use the Python database and analysis modules directly. A separate
API service is not required for this local version. Streamlit is a reasonable
small interface option because it supports interactive Python data apps;
SQLite can be accessed through Python’s built-in `sqlite3` module, without a
separate database server. See the [Streamlit guide](https://docs.streamlit.io/get-started)
and [Python `sqlite3` guide](https://docs.python.org/3/library/sqlite3.html).

## Questions the database should help answer

### Data and quality

1. How many rows are in each curated table, and do those totals match the
   generation summary?
2. Which known missing values and rejected rows were recorded by the data
   quality report?
3. Do all loans, repayments, snapshots, transactions, alerts, and
   investigations point to existing parent records?

### Credit risk

4. How many loans are current, late, or in default at the reporting-period
   end?
5. How do default and delinquency counts vary by loan product, origination
   year, or customer segment?
6. How does DPD and arrears change across month-end snapshots for a selected
   loan?
7. Which earlier repayment and customer features are available at a chosen
   prediction date for the baseline model?

### Transaction monitoring and review

8. How many alerts were created by each rule, severity, and month?
9. Which transactions triggered more than one rule, and which rules matched?
10. Which customers have several alerts in the reporting period? What
    transactions and rule descriptions support those alerts?
11. What share of alerts has an investigation, and what are the synthetic
    investigation statuses and outcomes?
12. For one selected alert, can a reviewer see the transaction, rule,
    customer, related account activity, and relevant loan context together?

The queries should keep the underlying facts visible. For example, report
“three alerts matched these rules” instead of combining alerts and loan
default into an unexplained all-purpose risk score.

## Using the database for later ML

If a model is added, the database is the source for its training and scoring
rows. A documented SQL query or view should select the population, prediction
date, target, and eligible input fields. Python can read that query into a
Pandas DataFrame for feature preparation and model training.

```text
SQLite tables
     ↓ documented SQL query
Pandas training/scoring rows
     ↓ features available at the prediction date
scikit-learn baseline and evaluation
     ↓
saved model artifact + evaluation report
```

For a default model, exclude information that became known only after the
chosen prediction date. In particular, do not use the eventual default flag,
default date, or later snapshots as if they were known in advance. Keep the
training query and feature definitions with the model report so the result can
be explained and reproduced.

For transaction monitoring, the current rule engine already provides
explainable review signals. A future anomaly score may rank unusual
transactions, but the synthetic data has no reliable real-world crime labels
with which to claim fraud-detection accuracy. Any such score must be presented
as unusualness for review, not as a fraud probability.

scikit-learn provides evaluation metrics and data-splitting methods. For this
project, the evaluation should respect time: train on earlier records and
evaluate on a later period, with no future information in training features.
See the official [model evaluation](https://scikit-learn.org/stable/modules/model_evaluation.html)
and [cross-validation](https://scikit-learn.org/stable/modules/cross_validation.html)
guides.

## Version 1 completion checklist

- [x] Curated files load into a local SQLite database with documented table
  links and checked row counts.
- [x] The initial SQL questions run and their purpose is explained. Their
  observed results can be reviewed by running the documented commands.
- [x] One baseline credit-risk experiment reads its data from the database,
  avoids future-data leakage, and tracks a held-out evaluation report in
  MLflow.
- [x] The local review app can show an alert and its linked evidence.
- [ ] The complete local workflow and its limitations are documented and
  covered by tests for the critical data paths.

When these items are done, version 1 is finished. A result that is weak or
unhelpful is still a valid learning outcome if it is measured and explained;
the project does not need another subsystem just to appear complete.

## Possible additions after version 1

These are optional follow-up ideas. Pick one only if it answers a clear
question or adds a useful learning goal:

- **Transaction anomaly experiment:** compare a simple anomaly-ranking method
  with the existing rules; inspect example records and document that the score
  is not proof of crime.
- **Policy lookup:** search a small set of fictional policy documents and
  show the exact passages used. Start with ordinary text search before
  considering embeddings or a vector database.
- **Evidence-linked draft summary:** let an LLM prepare a draft from records
  already selected for a case, require links to the evidence, and keep a
  person responsible for review. This adds an external model dependency and
  should be attempted only after the non-LLM review flow works.
- **API:** add FastAPI if a separate client or backend boundary becomes a
  concrete need. It is not required for the local Streamlit version.
- **Multi-user hosting:** consider PostgreSQL, authentication, audit logging,
  and deployment only if the project needs concurrent users or a hosted demo.

The current project remains synthetic and educational even if any of these
extensions are built. Do not add real customer, employer, or confidential
information.
