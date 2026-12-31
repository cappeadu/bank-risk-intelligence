# Credit-risk baseline experiment

This stage runs one small educational experiment using the project’s SQLite
database. It asks: **using only loan contract information known at
origination, can a simple model identify loans that reach the project’s
90-days-past-due default definition during the next 12 calendar months?**

It does not make lending decisions. A model result is a practice signal from
synthetic data, not a real-world estimate of a customer’s risk.

## Data flow

```mermaid
flowchart LR
    A[SQLite loans table] --> B[Saved training SQL]
    B --> C[12-month outcome label and date split]
    C --> D[Prior-only reference]
    C --> E[Logistic regression pipeline]
    D --> F[Metrics and model artifacts]
    E --> F
    F --> G[Local MLflow tracking database and UI]
```

The SQL query reads eligible loans from `loans`. Python creates the target
from `default_date`, then creates both model runs from the same training and
test rows. `default_date` is used only to create the target; it is never a
model input.

## Target and time split

- A loan is a positive example when its first recorded default date is on or
  before 12 calendar months after origination. The 12-month date is clamped to
  month-end when needed, such as 29 February becoming 28 February the next
  year.
- A missing default date, or a date after that horizon, is a negative example.
- Loans are included only when the full 12-month outcome window is visible by
  31 December 2025. This excludes 2025 originations.
- Train on loans originated in 2022 and 2023. Evaluate once on loans
  originated in 2024. No loan appears in both groups.

The current database produced 3,971 training loans (516 defaults within 12
months) and 2,441 test loans (316 defaults within 12 months). Those counts
describe this database; regenerating data with different settings could
change them.

## Observed result on the current generated data

| Model | Average precision | ROC-AUC | Precision at 0.5 | Recall at 0.5 |
| --- | ---: | ---: | ---: | ---: |
| Prior-only reference | 0.1295 | 0.5000 | 0.0000 | 0.0000 |
| Logistic regression | 0.1387 | 0.5025 | 0.0000 | 0.0000 |

The logistic model ranked defaults only slightly better than the prior-only
reference, and its ROC-AUC was close to 0.5. Neither model predicted any
defaults at the demonstration threshold of 0.5, so precision and recall at
that threshold are zero. This is a useful reminder that the threshold is not
the same thing as the ranking metric, and that this synthetic experiment has
not shown strong predictive power.

## Features and models

The inputs are loan product, loan amount, annual interest rate, loan term,
loan purpose, and origination month. Numeric fields are scaled for logistic
regression; text categories are converted to indicator columns. These are
ordinary scikit-learn preprocessing steps: scaling puts numeric fields on
comparable ranges, and one-hot encoding lets the model use text categories.

Two models use the same split:

1. **Prior-only reference:** predicts the training set’s default frequency
   without using loan details. It shows what the learned model must improve
   on.
2. **Logistic regression:** a small, commonly used classification model. Its
   predictions are compared with the prior-only reference.

The repayment profile used to create synthetic outcomes may not be
predictable from these limited contract fields. Similar or weak results are
valid findings for this educational experiment.

## Metrics and MLflow

Each run records average precision, ROC-AUC, precision and recall at a 0.5
threshold, plus a confusion matrix. Average precision is the main comparison
metric because defaults are less common than non-defaults. The 0.5 threshold
is for a consistent demonstration; it is not an approved operating threshold.

MLflow records two runs in one experiment, including the split and target
settings, feature names, metrics, fitted model, and JSON evaluation report.
In MLflow 3, the fitted models have their own Logged Models view; the JSON
reports appear with the individual runs. Tracking is local:
`mlruns/mlflow.db` stores run metadata and
`mlruns/artifacts/` stores models and reports. No external tracking service is
used. The SQLite metadata file keeps this compatible with the current MLflow
tracking backend without requiring a separate database service. MLflow
provides a UI for comparing parameters, metrics, and artifacts in runs
([official Tracking guide](https://mlflow.org/docs/latest/tracking/)).

## Run the experiment

Run these commands from the repository root after generating and loading the
datasets:

```powershell
uv sync
uv run python -m bank_risk_data.credit_risk
```

The command prints train/test counts, metrics, and MLflow run IDs. To view the
tracked runs, start the local UI in a second terminal:

```powershell
uv run mlflow server --backend-store-uri sqlite:///mlruns/mlflow.db --host 127.0.0.1 --port 5000
```

Then open `http://127.0.0.1:5000` and select the
`synthetic-credit-default-12-month` experiment. Stop the UI with `Ctrl+C`
when finished. The UI command starts a local process only for viewing runs;
the experiment itself writes directly to the local SQLite tracking file. The
tracking database and artifacts are ignored by Git.

## Test the experiment

Run the focused tests:

```powershell
uv run pytest tests/credit_risk -q
```

They check the 12-month boundary (including leap-day clamping), target labels,
full-window cohort, time split, feature exclusion, deterministic model
predictions, finite metrics, and MLflow run/artifact creation in a temporary
local tracking database.

Run the complete project suite with `uv run pytest -q`.

## Terminology

- **Target**: the outcome the model is asked to estimate; here, default
  within 12 months.
- **Feature**: a model input available at prediction time; here, loan
  contract details recorded at origination.
- **Temporal split**: separating records by date, so later loans form the
  test group and earlier loans form the training group.
- **Average precision**: a summary of how well positive cases are ranked
  above negative cases, useful when positives are less common.
- **Run**: one model fit and evaluation recorded by MLflow.
