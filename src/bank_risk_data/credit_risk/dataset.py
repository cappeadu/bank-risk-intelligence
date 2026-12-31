"""Load and prepare the point-in-time-safe 12-month default dataset."""

from __future__ import annotations

import calendar
from datetime import date
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, ConfigDict

from bank_risk_data.query_runner import SqlQueryRequest, execute_sql_query

QUERY_PATH = Path("sql/credit_risk/default_12_month_training_population.sql")
REQUIRED_COLUMNS = {
    "loan_id",
    "loan_product_type",
    "loan_amount",
    "annual_interest_rate",
    "loan_term_months",
    "loan_purpose",
    "origination_date",
    "default_date",
}
NUMERIC_FEATURES = ("loan_amount", "annual_interest_rate", "loan_term_months")
CATEGORICAL_FEATURES = (
    "loan_product_type",
    "loan_purpose",
    "origination_month",
)
FEATURE_COLUMNS = (*NUMERIC_FEATURES, *CATEGORICAL_FEATURES)
LABEL_COLUMN = "default_within_12_months"


class CreditRiskDataError(ValueError):
    """Raised when the database rows cannot form the agreed training dataset."""


class CreditRiskDataset(BaseModel):
    """Prepared model inputs and labels, separated by origination year."""

    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True)

    train_features: pd.DataFrame
    train_labels: pd.Series
    test_features: pd.DataFrame
    test_labels: pd.Series
    row_counts: dict[str, int]
    positive_counts: dict[str, int]


def _parse_date(value: object, field_name: str) -> date:
    if value is None or pd.isna(value):
        raise CreditRiskDataError(f"{field_name} cannot be missing")
    try:
        return pd.Timestamp(value).date()
    except (TypeError, ValueError) as exc:
        raise CreditRiskDataError(f"{field_name} contains an invalid date: {value!r}") from exc


def _add_calendar_months(value: date, months: int) -> date:
    """Add calendar months, clamping dates such as 29 February to month-end."""
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def load_training_rows(
    database_path: Path,
    query_path: Path = QUERY_PATH,
) -> pd.DataFrame:
    """Read the saved training population query from the SQLite database."""
    result = execute_sql_query(
        SqlQueryRequest(database_path=database_path, query_path=query_path)
    )
    frame = pd.DataFrame(result.rows, columns=result.columns)
    missing = REQUIRED_COLUMNS - set(frame.columns)
    if missing:
        raise CreditRiskDataError(
            f"training query is missing required columns: {sorted(missing)}"
        )
    if frame.empty:
        raise CreditRiskDataError("training query returned no eligible loans")
    if frame["loan_id"].isna().any() or frame["loan_id"].duplicated().any():
        raise CreditRiskDataError("training query must return unique, present loan IDs")
    return frame


def prepare_dataset(rows: pd.DataFrame) -> CreditRiskDataset:
    """Create labels and a 2022–2023 train / 2024 test split.

    Contract terms and the calendar month of origination are the only model
    features. `default_date` is used only as the outcome event date.
    """
    missing = REQUIRED_COLUMNS - set(rows.columns)
    if missing:
        raise CreditRiskDataError(
            f"training rows are missing required columns: {sorted(missing)}"
        )
    if rows.empty:
        raise CreditRiskDataError("training rows cannot be empty")
    if rows["loan_id"].isna().any() or rows["loan_id"].duplicated().any():
        raise CreditRiskDataError("training rows must have unique, present loan IDs")

    frame = rows.loc[:, sorted(REQUIRED_COLUMNS)].copy()
    frame["origination_date"] = frame["origination_date"].map(
        lambda value: _parse_date(value, "origination_date")
    )
    frame["origination_year"] = frame["origination_date"].map(lambda value: value.year)
    frame["origination_month"] = frame["origination_date"].map(
        lambda value: f"{value.month:02d}"
    )

    invalid_years = ~frame["origination_year"].isin([2022, 2023, 2024])
    if invalid_years.any():
        raise CreditRiskDataError("training rows must be from origination years 2022–2024")

    target_values: list[int] = []
    for origination, default_value in zip(
        frame["origination_date"], frame["default_date"], strict=True
    ):
        horizon_end = _add_calendar_months(origination, 12)
        if horizon_end > date(2025, 12, 31):
            raise CreditRiskDataError(
                "training query included a loan without a complete 12-month window"
            )
        if default_value is None or pd.isna(default_value):
            target_values.append(0)
            continue
        default_date = _parse_date(default_value, "default_date")
        if default_date < origination:
            raise CreditRiskDataError("default_date cannot precede origination_date")
        target_values.append(int(default_date <= horizon_end))

    frame[LABEL_COLUMN] = target_values
    feature_frame = frame.loc[:, FEATURE_COLUMNS].copy()
    if feature_frame.isna().any().any():
        missing_features = feature_frame.columns[feature_frame.isna().any()].tolist()
        raise CreditRiskDataError(
            f"contract features contain missing values: {missing_features}"
        )
    for column in NUMERIC_FEATURES:
        feature_frame[column] = pd.to_numeric(feature_frame[column], errors="coerce")
        if feature_frame[column].isna().any():
            raise CreditRiskDataError(f"numeric feature {column} contains invalid values")

    train_mask = frame["origination_year"].isin([2022, 2023])
    test_mask = frame["origination_year"].eq(2024)
    if not train_mask.any() or not test_mask.any():
        raise CreditRiskDataError("both training and 2024 test rows are required")

    train_features = feature_frame.loc[train_mask].reset_index(drop=True)
    train_labels = pd.Series(
        frame.loc[train_mask, LABEL_COLUMN].to_numpy(dtype="int64"), name=LABEL_COLUMN
    )
    test_features = feature_frame.loc[test_mask].reset_index(drop=True)
    test_labels = pd.Series(
        frame.loc[test_mask, LABEL_COLUMN].to_numpy(dtype="int64"), name=LABEL_COLUMN
    )
    if train_labels.nunique() != 2 or test_labels.nunique() != 2:
        raise CreditRiskDataError(
            "training and test splits must each contain default and non-default loans"
        )

    return CreditRiskDataset(
        train_features=train_features,
        train_labels=train_labels,
        test_features=test_features,
        test_labels=test_labels,
        row_counts={"train": len(train_labels), "test": len(test_labels)},
        positive_counts={
            "train": int(train_labels.sum()),
            "test": int(test_labels.sum()),
        },
    )
