"""Write raw, curated, and quarantined synthetic CSV files to disk."""

from pathlib import Path

import pandas as pd

from bank_risk_data.curation import CurationResult


def write_curation_outputs(
    result: CurationResult,
    output_root: str | Path = "data",
) -> dict[str, Path]:
    """Write eight raw and curated CSVs plus a non-core quarantine CSV.

    Raw files go under ``raw/`` and curated files under ``processed/``. The
    invalid-reference file is a review artifact under ``rejected/``; it is not
    one of the eight core datasets.
    """
    if not isinstance(result, CurationResult):
        raise TypeError("result must be a CurationResult instance")
    root = Path(output_root)
    raw_dir = root / "raw"
    curated_dir = root / "processed"
    rejected_dir = root / "rejected"
    for directory in (raw_dir, curated_dir, rejected_dir):
        directory.mkdir(parents=True, exist_ok=True)

    written: dict[str, Path] = {}
    for name, frame in result.raw_datasets.as_ordered_dict().items():
        path = raw_dir / f"{name}.csv"
        _write_csv(frame, path)
        written[f"raw_{name}"] = path
    for name, frame in result.curated_datasets.as_ordered_dict().items():
        path = curated_dir / f"{name}.csv"
        _write_csv(frame, path)
        written[f"curated_{name}"] = path

    quarantine_path = rejected_dir / "transactions_invalid_customer_reference.csv"
    _write_csv(result.quarantined_transactions, quarantine_path)
    written["quarantined_transactions"] = quarantine_path
    return written


def _write_csv(frame: pd.DataFrame, path: Path) -> None:
    """Write a DataFrame without its in-memory index and wrap filesystem errors."""
    try:
        frame.to_csv(path, index=False)
    except OSError as exc:
        raise OSError(f"could not write dataset file {path}: {exc}") from exc
