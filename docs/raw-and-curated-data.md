# Raw and curated synthetic data

This guide explains what happens after the eight in-memory datasets have been
generated. The same generated records are saved in two forms: **raw** files
show the deliberately introduced data-quality problems, while **curated**
files are prepared for later analytics and application work.

## What the pipeline does

```text
Generate the eight core datasets
              ↓
Add four configured data-quality defects
              ↓
Save raw CSV files
              ↓
Remove exact duplicate transaction rows
and quarantine transactions with unknown customers
              ↓
Save curated CSV files and the quarantine file
```

The flow uses the configured random seed, so the same configuration produces
the same generated data and the same defect locations.

## The four raw-data defects

The rates are applied to the generated base dataset counts and rounded to the
nearest whole record.

| Defect | What appears in raw data | Curation decision |
| --- | --- | --- |
| 1% missing employment status | Employment is blank on selected customers. | Keep it blank. There is no evidence to fill in a person's employment. |
| 2% missing annual income | Income is blank on selected customers. | Keep it blank. Do not guess a financial value. |
| 0.1% duplicate transaction IDs | Exact copies of selected transactions are appended. | Keep one copy of each identical transaction. If rows share an ID but disagree on their contents, stop and raise an error for review. |
| 0.05% invalid transaction customer references | Additional transaction rows refer to customer IDs that do not exist. | Remove these rows from the curated core dataset and save them for review in a separate quarantine file. |

Transaction defects are added as extra raw rows instead of changing the
generated valid transaction records. This keeps the configured 200,000 valid
transactions after deduplication and quarantine. The raw transaction count is
therefore larger by the duplicate and invalid-reference rows. The rows in
quarantine are not a ninth core dataset.

Missing employment and income values remain null in curated customers. That is
intentional: a blank value is safer than a made-up replacement. Later
validation will distinguish these known blanks from unexpected nulls in fields
that are required.

## Where files go

The pipeline writes eight CSVs in each core folder:

```text
data/
├── raw/          # eight generated datasets with deliberate defects
├── processed/    # eight curated core datasets
└── rejected/     # transactions excluded because the customer ID is unknown
```

Generated files are ignored by Git. The rejected transaction file is a review
artifact, not part of the eight-dataset schema.

## Run the generation and curation stage

From the repository root, start an interactive Python session with `uv`:

```powershell
uv run python -i
```

Then run:

```python
from bank_risk_data.config import load_generation_config
from bank_risk_data.pipeline import generate_raw_and_curated_datasets

config = load_generation_config("config/generation_config.yaml")
result = generate_raw_and_curated_datasets(config)
print({name: len(frame) for name, frame in result.curated_datasets.as_ordered_dict().items()})
print("duplicate transaction rows removed:", result.duplicate_transaction_rows_removed)
print("invalid references quarantined:", result.invalid_customer_reference_rows_quarantined)
```

The function generates all eight datasets, adds the four defects, curates the
data, and writes CSVs under `data/`. Use a different output folder by passing
it as the second argument, for example
`generate_raw_and_curated_datasets(config, "./sample-output")`.

This stage does not yet produce the validation report, data-quality report,
data dictionary, or generation summary. Those are the next implementation
stage.
