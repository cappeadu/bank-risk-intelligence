"""Inject the deliberately configured defects into generated raw datasets."""

import logging
import math

import numpy as np
import pandas as pd

from bank_risk_data.config import GenerationConfig
from bank_risk_data.pipeline import GeneratedDatasets

logger = logging.getLogger(__name__)


def _row_count(size: int, rate: float) -> int:
    """Round a configured defect rate to the nearest whole record."""
    return math.floor(size * rate + 0.5)


def inject_raw_data_quality_defects(
    datasets: GeneratedDatasets,
    config: GenerationConfig,
    rng: np.random.Generator,
) -> GeneratedDatasets:
    """Return raw datasets with the four configured defects reproducibly added.

    Missing customer profile values are set on existing records. Transaction
    defects are additive: duplicate transaction rows repeat an existing row,
    while invalid-reference rows are copies with a new transaction ID and a
    customer ID that does not exist. This preserves the clean source records so
    curation can recover the generated target counts without inventing data.
    """
    if not isinstance(datasets, GeneratedDatasets):
        raise TypeError("datasets must be a GeneratedDatasets instance")
    if not isinstance(config, GenerationConfig):
        raise TypeError("config must be a validated GenerationConfig instance")

    raw = {name: frame.copy(deep=True) for name, frame in datasets.as_ordered_dict().items()}
    customers = raw["customers"]
    transactions = raw["transactions"]
    for column in ("customer_id", "employment_status", "annual_income"):
        if column not in customers:
            raise ValueError(f"customers is missing required column {column!r}")
    for column in ("transaction_id", "customer_id"):
        if column not in transactions:
            raise ValueError(f"transactions is missing required column {column!r}")
    if customers["customer_id"].isna().any() or customers["customer_id"].duplicated().any():
        raise ValueError("customer_id values must be present and unique before defect injection")
    if transactions["transaction_id"].isna().any() or transactions["transaction_id"].duplicated().any():
        raise ValueError("transaction_id values must be present and unique before defect injection")

    quality = config.data_quality
    employment_count = _row_count(len(customers), quality.missing_employment_rate)
    income_count = _row_count(len(customers), quality.missing_income_rate)
    employment_indices = rng.choice(customers.index.to_numpy(), size=employment_count, replace=False)
    income_indices = rng.choice(customers.index.to_numpy(), size=income_count, replace=False)
    customers.loc[employment_indices, "employment_status"] = pd.NA
    customers.loc[income_indices, "annual_income"] = np.nan

    base_transaction_count = len(transactions)
    duplicate_count = _row_count(base_transaction_count, quality.duplicate_transaction_rate)
    invalid_reference_count = _row_count(
        base_transaction_count, quality.invalid_customer_reference_rate
    )
    if duplicate_count > base_transaction_count or invalid_reference_count > base_transaction_count:
        raise ValueError("transaction defect rates cannot select more rows than exist")

    duplicate_indices = rng.choice(
        transactions.index.to_numpy(), size=duplicate_count, replace=False
    )
    duplicate_rows = transactions.loc[duplicate_indices].copy()
    invalid_indices = rng.choice(
        transactions.index.to_numpy(), size=invalid_reference_count, replace=False
    )
    invalid_rows = transactions.loc[invalid_indices].copy()
    existing_transaction_ids = set(transactions["transaction_id"])
    invalid_rows["transaction_id"] = [
        f"DQ_INVALID_CUSTOMER_REF_{number:07d}"
        for number in range(1, invalid_reference_count + 1)
    ]
    if set(invalid_rows["transaction_id"]) & existing_transaction_ids:
        raise ValueError("generated invalid-reference transaction IDs collided with existing IDs")
    invalid_rows["customer_id"] = [
        f"INVALID_CUSTOMER_{number:07d}"
        for number in range(1, invalid_reference_count + 1)
    ]
    raw["transactions"] = pd.concat(
        [transactions, duplicate_rows, invalid_rows], ignore_index=True
    )

    result = GeneratedDatasets(**raw)
    logger.info(
        "Injected raw data-quality defects: missing employment=%s, missing income=%s, "
        "duplicate transaction rows=%s, invalid customer references=%s",
        employment_count,
        income_count,
        duplicate_count,
        invalid_reference_count,
    )
    return result
