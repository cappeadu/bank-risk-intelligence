from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bank_risk_data.config import load_generation_config
from bank_risk_data.curation import curate_datasets
from bank_risk_data.defects import inject_raw_data_quality_defects
from bank_risk_data.outputs import write_curation_outputs
from bank_risk_data.pipeline import GeneratedDatasets


def _config():
    return load_generation_config("config/generation_config.yaml")


def _datasets() -> GeneratedDatasets:
    customers = pd.DataFrame(
        {
            "customer_id": [f"CUST{number:05d}" for number in range(2_000)],
            "employment_status": ["Employed"] * 2_000,
            "annual_income": [35_000.0] * 2_000,
        }
    )
    transactions = pd.DataFrame(
        {
            "transaction_id": [f"TX{number:07d}" for number in range(2_000)],
            "customer_id": [f"CUST{number:05d}" for number in range(2_000)],
            "amount": np.arange(2_000, dtype=float),
        }
    )
    empty = pd.DataFrame({"record_id": []})
    return GeneratedDatasets(
        customers=customers,
        loans=empty.copy(),
        repayments=empty.copy(),
        loan_monthly_snapshots=empty.copy(),
        transactions=transactions,
        monitoring_rules=empty.copy(),
        alerts=empty.copy(),
        investigations=empty.copy(),
    )


def test_defects_are_reproducible_and_curated_without_inventing_values():
    source = _datasets()
    config = _config()
    raw_a = inject_raw_data_quality_defects(
        source, config, np.random.default_rng(config.project.random_seed + 1)
    )
    raw_b = inject_raw_data_quality_defects(
        source, config, np.random.default_rng(config.project.random_seed + 1)
    )

    pd.testing.assert_frame_equal(raw_a.customers, raw_b.customers)
    pd.testing.assert_frame_equal(raw_a.transactions, raw_b.transactions)
    assert raw_a.customers["employment_status"].isna().sum() == 20
    assert raw_a.customers["annual_income"].isna().sum() == 40
    assert len(raw_a.transactions) == 2_003
    assert raw_a.transactions["transaction_id"].duplicated().sum() == 2
    assert (~raw_a.transactions["customer_id"].isin(source.customers["customer_id"])).sum() == 1

    result = curate_datasets(raw_a)
    assert len(result.curated_datasets.transactions) == 2_000
    assert result.duplicate_transaction_rows_removed == 2
    assert result.invalid_customer_reference_rows_quarantined == 1
    assert len(result.quarantined_transactions) == 1
    assert result.missing_employment_values_retained == 20
    assert result.missing_income_values_retained == 40
    assert result.curated_datasets.customers["employment_status"].isna().sum() == 20
    assert result.curated_datasets.customers["annual_income"].isna().sum() == 40
    assert result.curated_datasets.transactions["transaction_id"].is_unique
    assert result.curated_datasets.transactions["customer_id"].isin(
        result.curated_datasets.customers["customer_id"]
    ).all()

    # Defect injection must not mutate the generated source datasets.
    assert source.customers["employment_status"].notna().all()
    assert source.customers["annual_income"].notna().all()
    assert len(source.transactions) == 2_000


def test_curation_rejects_conflicting_rows_with_same_transaction_id():
    raw = _datasets()
    conflicting = pd.concat([raw.transactions, raw.transactions.iloc[[0]]], ignore_index=True)
    conflicting.loc[len(conflicting) - 1, "amount"] = -1.0
    raw = raw.model_copy(update={"transactions": conflicting})

    with pytest.raises(ValueError, match="conflicting transaction rows"):
        curate_datasets(raw)


def test_output_writer_creates_eight_raw_and_curated_files(tmp_path: Path):
    config = _config()
    raw = inject_raw_data_quality_defects(
        _datasets(), config, np.random.default_rng(config.project.random_seed + 1)
    )
    result = curate_datasets(raw)
    written = write_curation_outputs(result, tmp_path / "data")

    assert len([path for key, path in written.items() if key.startswith("raw_")]) == 8
    assert len([path for key, path in written.items() if key.startswith("curated_")]) == 8
    assert len(written) == 17
    assert all(path.is_file() for path in written.values())
    raw_transactions = pd.read_csv(tmp_path / "data/raw/transactions.csv")
    curated_transactions = pd.read_csv(tmp_path / "data/processed/transactions.csv")
    quarantined = pd.read_csv(
        tmp_path / "data/rejected/transactions_invalid_customer_reference.csv"
    )
    assert len(raw_transactions) == 2_003
    assert len(curated_transactions) == 2_000
    assert len(quarantined) == 1
