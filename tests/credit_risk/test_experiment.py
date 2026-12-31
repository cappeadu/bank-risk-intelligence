from __future__ import annotations

import sqlite3
from pathlib import Path

import mlflow
from mlflow.tracking import MlflowClient

from bank_risk_data.credit_risk.dataset import prepare_dataset
from bank_risk_data.credit_risk.experiment import (
    CreditRiskExperimentRequest,
    _build_logistic_pipeline,
    run_credit_risk_experiment,
    tracking_uri_for_directory,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
QUERY_PATH = PROJECT_ROOT / "sql/credit_risk/default_12_month_training_population.sql"


def _rows():
    import pandas as pd

    return pd.DataFrame(
        [
            ("L001", "personal", 5000, 12.0, 24, "home", "2022-01-15", "2022-12-31"),
            ("L002", "auto", 12000, 8.0, 36, "vehicle", "2022-02-01", None),
            ("L003", "personal", 7000, 10.0, 24, "other", "2023-04-30", "2024-04-29"),
            ("L004", "auto", 15000, 7.0, 48, "vehicle", "2023-05-01", "2024-05-02"),
            ("L005", "personal", 8000, 9.0, 36, "home", "2024-02-29", "2025-02-28"),
            ("L006", "auto", 14000, 6.0, 48, "vehicle", "2024-02-28", "2025-03-01"),
            ("L007", "personal", 4000, 13.0, 12, "other", "2024-06-01", None),
            ("L008", "auto", 18000, 5.0, 60, "vehicle", "2024-08-01", "2024-09-01"),
        ],
        columns=[
            "loan_id",
            "loan_product_type",
            "loan_amount",
            "annual_interest_rate",
            "loan_term_months",
            "loan_purpose",
            "origination_date",
            "default_date",
        ],
    )


def _write_database(database_path: Path) -> None:
    frame = _rows()
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE loans (
                loan_id TEXT PRIMARY KEY,
                loan_product_type TEXT,
                loan_amount REAL,
                annual_interest_rate REAL,
                loan_term_months INTEGER,
                loan_purpose TEXT,
                origination_date TEXT,
                default_date TEXT
            )
            """
        )
        connection.executemany(
            "INSERT INTO loans VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            frame.itertuples(index=False, name=None),
        )


def test_logistic_pipeline_is_repeatable_with_fixed_seed() -> None:
    dataset = prepare_dataset(_rows())
    first = _build_logistic_pipeline(random_seed=42)
    second = _build_logistic_pipeline(random_seed=42)

    first.fit(dataset.train_features, dataset.train_labels)
    second.fit(dataset.train_features, dataset.train_labels)

    assert first.predict_proba(dataset.test_features).tolist() == second.predict_proba(
        dataset.test_features
    ).tolist()


def test_experiment_tracks_both_runs_and_artifacts(tmp_path: Path) -> None:
    database_path = tmp_path / "loans.sqlite3"
    tracking_directory = tmp_path / "mlruns"
    _write_database(database_path)

    summary = run_credit_risk_experiment(
        CreditRiskExperimentRequest(
            database_path=database_path,
            query_path=QUERY_PATH,
            tracking_directory=tracking_directory,
        )
    )

    assert summary.training_rows == 4
    assert summary.training_defaults == 2
    assert summary.test_rows == 4
    assert summary.test_defaults == 2
    assert set(summary.run_ids) == {"prior_baseline", "logistic_regression"}
    for metrics in summary.metrics.values():
        assert set(metrics) == {
            "average_precision",
            "roc_auc",
            "precision_at_0_5",
            "recall_at_0_5",
        }
        assert all(0 <= value <= 1 for value in metrics.values())

    client = MlflowClient(
        tracking_uri=tracking_uri_for_directory(tracking_directory)
    )
    experiment = client.get_experiment_by_name(summary.experiment_name)
    assert experiment is not None
    runs = client.search_runs(experiment_ids=[experiment.experiment_id])
    assert len(runs) == 2
    for run in runs:
        assert run.data.params["target"] == "default_within_12_calendar_months"
        assert run.data.metrics["average_precision"] >= 0
        artifacts = {artifact.path for artifact in client.list_artifacts(run.info.run_id)}
        assert "evaluation_report.json" in artifacts

    logged_models = client.search_logged_models(
        experiment_ids=[experiment.experiment_id]
    )
    assert len(logged_models) == 2
    assert {model.source_run_id for model in logged_models} == {
        run.info.run_id for run in runs
    }
    for model in logged_models:
        model_directory = Path(
            mlflow.artifacts.download_artifacts(f"models:/{model.model_id}")
        )
        assert (model_directory / "MLmodel").is_file()
