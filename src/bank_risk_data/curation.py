"""Apply documented, conservative curation to the raw synthetic datasets."""

import logging

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from bank_risk_data.pipeline import GeneratedDatasets

logger = logging.getLogger(__name__)


class CurationResult(BaseModel):
    """Curated core datasets and the transaction rows held for review."""

    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True)

    raw_datasets: GeneratedDatasets
    curated_datasets: GeneratedDatasets
    quarantined_transactions: pd.DataFrame
    duplicate_transaction_rows_removed: int = Field(ge=0)
    invalid_customer_reference_rows_quarantined: int = Field(ge=0)
    missing_employment_values_retained: int = Field(ge=0)
    missing_income_values_retained: int = Field(ge=0)


def _check_duplicate_payloads(transactions: pd.DataFrame) -> None:
    """Reject same-ID rows with conflicting content instead of choosing silently."""
    duplicate_rows = transactions[
        transactions.duplicated("transaction_id", keep=False)
    ]
    if duplicate_rows.empty:
        return
    for transaction_id, group in duplicate_rows.groupby("transaction_id", sort=False):
        if group.nunique(dropna=False).gt(1).any():
            raise ValueError(
                "conflicting transaction rows share transaction_id "
                f"{transaction_id!r}; manual review is required"
            )


def curate_datasets(raw_datasets: GeneratedDatasets) -> CurationResult:
    """Deduplicate exact transaction copies and quarantine unknown customer refs.

    Missing employment and income values remain null because the generator has
    no source evidence from which to infer replacements. Other core datasets
    are copied without changing rows or values.
    """
    if not isinstance(raw_datasets, GeneratedDatasets):
        raise TypeError("raw_datasets must be a GeneratedDatasets instance")

    raw = {name: frame.copy(deep=True) for name, frame in raw_datasets.as_ordered_dict().items()}
    customers = raw["customers"]
    transactions = raw["transactions"]
    missing_customer_columns = {
        "customer_id",
        "employment_status",
        "annual_income",
    } - set(customers.columns)
    if missing_customer_columns:
        raise ValueError(
            f"customers is missing required columns: {sorted(missing_customer_columns)}"
        )
    if not {"transaction_id", "customer_id"}.issubset(transactions.columns):
        raise ValueError("transactions must contain transaction_id and customer_id")
    if transactions["transaction_id"].isna().any():
        raise ValueError("transactions cannot have missing transaction_id values")

    _check_duplicate_payloads(transactions)
    deduplicated = transactions.drop_duplicates("transaction_id", keep="first").copy()
    valid_customer_ids = set(customers["customer_id"].dropna())
    invalid_reference_mask = ~deduplicated["customer_id"].isin(valid_customer_ids)
    quarantined = deduplicated.loc[invalid_reference_mask].copy().reset_index(drop=True)
    curated_transactions = deduplicated.loc[~invalid_reference_mask].copy().reset_index(drop=True)

    curated = {name: frame.copy(deep=True) for name, frame in raw.items()}
    curated["transactions"] = curated_transactions
    curated_datasets = GeneratedDatasets(**curated)
    result = CurationResult(
        raw_datasets=raw_datasets,
        curated_datasets=curated_datasets,
        quarantined_transactions=quarantined,
        duplicate_transaction_rows_removed=len(transactions) - len(deduplicated),
        invalid_customer_reference_rows_quarantined=len(quarantined),
        missing_employment_values_retained=int(customers["employment_status"].isna().sum()),
        missing_income_values_retained=int(customers["annual_income"].isna().sum()),
    )
    logger.info(
        "Curated datasets: removed %s exact duplicate transaction row(s), quarantined %s "
        "invalid customer reference row(s), retained %s missing employment and %s missing income value(s)",
        result.duplicate_transaction_rows_removed,
        result.invalid_customer_reference_rows_quarantined,
        result.missing_employment_values_retained,
        result.missing_income_values_retained,
    )
    return result
