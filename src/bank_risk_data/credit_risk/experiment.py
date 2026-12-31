"""Train, evaluate, and track the synthetic 12-month default baselines."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import mlflow
import mlflow.sklearn
import numpy as np
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient
from pydantic import BaseModel, ConfigDict, Field
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from bank_risk_data.credit_risk.dataset import (
    CATEGORICAL_FEATURES,
    NUMERIC_FEATURES,
    CreditRiskDataset,
    load_training_rows,
    prepare_dataset,
)

EXPERIMENT_NAME = "synthetic-credit-default-12-month"
RANDOM_SEED = 42
PREDICTION_THRESHOLD = 0.5


class CreditRiskExperimentRequest(BaseModel):
    """Validated paths and fixed experiment settings."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    database_path: Path = Path("data/banking_risk.sqlite3")
    query_path: Path = Path("sql/credit_risk/default_12_month_training_population.sql")
    tracking_directory: Path = Path("mlruns")
    experiment_name: str = EXPERIMENT_NAME
    random_seed: int = Field(default=RANDOM_SEED, ge=0)


class CreditRiskExperimentSummary(BaseModel):
    """Run IDs, row counts, and held-out metrics from both baselines."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    experiment_name: str
    training_rows: int
    training_defaults: int
    test_rows: int
    test_defaults: int
    run_ids: dict[str, str]
    metrics: dict[str, dict[str, float]]


def _build_logistic_pipeline(random_seed: int) -> Pipeline:
    preprocessing = ColumnTransformer(
        transformers=[
            ("numeric", StandardScaler(), list(NUMERIC_FEATURES)),
            (
                "categorical",
                OneHotEncoder(handle_unknown="ignore"),
                list(CATEGORICAL_FEATURES),
            ),
        ],
        remainder="drop",
    )
    return Pipeline(
        steps=[
            ("preprocessing", preprocessing),
            (
                "classifier",
                LogisticRegression(max_iter=1000, random_state=random_seed),
            ),
        ]
    )


def _evaluate_model(model: Any, dataset: CreditRiskDataset) -> dict[str, Any]:
    probabilities = model.predict_proba(dataset.test_features)[:, 1]
    predicted = (probabilities >= PREDICTION_THRESHOLD).astype("int64")
    labels = dataset.test_labels.to_numpy(dtype="int64")
    metrics = {
        "average_precision": float(average_precision_score(labels, probabilities)),
        "roc_auc": float(roc_auc_score(labels, probabilities)),
        "precision_at_0_5": float(
            precision_score(labels, predicted, zero_division=0)
        ),
        "recall_at_0_5": float(recall_score(labels, predicted, zero_division=0)),
    }
    if not all(np.isfinite(value) for value in metrics.values()):
        raise ValueError("model produced non-finite evaluation metrics")
    return {
        "metrics": metrics,
        "prediction_threshold": PREDICTION_THRESHOLD,
        "confusion_matrix_labels_0_then_1": confusion_matrix(
            labels, predicted, labels=[0, 1]
        ).tolist(),
        "test_default_count": int(labels.sum()),
        "test_row_count": int(len(labels)),
    }


def _log_run(
    *,
    run_name: str,
    model: Any,
    report: dict[str, Any],
    dataset: CreditRiskDataset,
    request: CreditRiskExperimentRequest,
) -> str:
    with mlflow.start_run(run_name=run_name) as active_run:
        mlflow.log_params(
            {
                "model": run_name,
                "target": "default_within_12_calendar_months",
                "default_definition": "first snapshot with days_past_due >= 90",
                "train_origination_years": "2022,2023",
                "test_origination_year": "2024",
                "numeric_features": ",".join(NUMERIC_FEATURES),
                "categorical_features": ",".join(CATEGORICAL_FEATURES),
                "prediction_threshold": PREDICTION_THRESHOLD,
                "random_seed": request.random_seed,
                "training_rows": dataset.row_counts["train"],
                "test_rows": dataset.row_counts["test"],
                "training_defaults": dataset.positive_counts["train"],
                "test_defaults": dataset.positive_counts["test"],
                "model_settings": (
                    "strategy=prior"
                    if run_name == "prior_baseline"
                    else "max_iter=1000"
                ),
            }
        )
        mlflow.log_metrics(report["metrics"])
        mlflow.log_dict(report, "evaluation_report.json")
        mlflow.sklearn.log_model(model, name="model")
        return active_run.info.run_id


def tracking_uri_for_directory(tracking_directory: Path) -> str:
    """Use a local SQLite metadata store under the ignored MLflow folder."""
    database_path = tracking_directory.resolve() / "mlflow.db"
    return f"sqlite:///{database_path.as_posix()}"


def run_credit_risk_experiment(
    request: CreditRiskExperimentRequest,
) -> CreditRiskExperimentSummary:
    """Run a prior baseline and logistic model, tracking both with MLflow."""
    if not isinstance(request, CreditRiskExperimentRequest):
        raise TypeError("request must be a CreditRiskExperimentRequest instance")
    rows = load_training_rows(request.database_path, request.query_path)
    dataset = prepare_dataset(rows)

    request.tracking_directory.mkdir(parents=True, exist_ok=True)
    artifact_directory = request.tracking_directory / "artifacts"
    artifact_directory.mkdir(parents=True, exist_ok=True)
    tracking_uri = tracking_uri_for_directory(request.tracking_directory)
    mlflow.set_tracking_uri(tracking_uri)
    client = MlflowClient(tracking_uri=tracking_uri)
    if client.get_experiment_by_name(request.experiment_name) is None:
        client.create_experiment(
            request.experiment_name,
            artifact_location=artifact_directory.resolve().as_uri(),
        )
    mlflow.set_experiment(request.experiment_name)

    models: dict[str, Any] = {
        "prior_baseline": DummyClassifier(strategy="prior"),
        "logistic_regression": _build_logistic_pipeline(request.random_seed),
    }
    run_ids: dict[str, str] = {}
    all_metrics: dict[str, dict[str, float]] = {}
    for run_name, model in models.items():
        model.fit(dataset.train_features, dataset.train_labels)
        report = _evaluate_model(model, dataset)
        run_ids[run_name] = _log_run(
            run_name=run_name,
            model=model,
            report=report,
            dataset=dataset,
            request=request,
        )
        all_metrics[run_name] = report["metrics"]

    return CreditRiskExperimentSummary(
        experiment_name=request.experiment_name,
        training_rows=dataset.row_counts["train"],
        training_defaults=dataset.positive_counts["train"],
        test_rows=dataset.row_counts["test"],
        test_defaults=dataset.positive_counts["test"],
        run_ids=run_ids,
        metrics=all_metrics,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the synthetic 12-month loan-default baseline experiment."
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=Path("data/banking_risk.sqlite3"),
        help="SQLite database path (default: data/banking_risk.sqlite3)",
    )
    parser.add_argument(
        "--query",
        type=Path,
        default=Path("sql/credit_risk/default_12_month_training_population.sql"),
        help="saved SQL training-population query",
    )
    parser.add_argument(
        "--mlflow-dir",
        type=Path,
        default=Path("mlruns"),
        help="local MLflow tracking folder (default: mlruns)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = run_credit_risk_experiment(
            CreditRiskExperimentRequest(
                database_path=args.database,
                query_path=args.query,
                tracking_directory=args.mlflow_dir,
            )
        )
    except (MlflowException, OSError, ValueError, TypeError) as exc:
        print(f"Credit-risk experiment failed: {exc}", file=sys.stderr)
        return 1

    print(f"MLflow experiment: {summary.experiment_name}")
    print(
        "Split: "
        f"train={summary.training_rows:,} rows / {summary.training_defaults:,} defaults; "
        f"test={summary.test_rows:,} rows / {summary.test_defaults:,} defaults"
    )
    for model_name, model_metrics in summary.metrics.items():
        print(f"\n{model_name} (run {summary.run_ids[model_name]}):")
        for metric_name, metric_value in model_metrics.items():
            print(f"  {metric_name}: {metric_value:.4f}")
    print("\nMLflow artifacts are stored in the configured local tracking folder.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
