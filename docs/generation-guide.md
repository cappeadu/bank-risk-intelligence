# Generate and inspect the datasets

This guide shows how to create the synthetic CSV files on your own computer.
It uses `uv` to create the project environment and run Python commands.

## Before you start

Install `uv` using its official installation instructions, then open a
PowerShell terminal in the repository folder. Check that `uv` is available:

```powershell
uv --version
```

Install or synchronize the project dependencies:

```powershell
uv sync
```

`uv sync` reads `pyproject.toml` and `uv.lock`, then prepares the environment
with the pinned project dependencies. The generator uses Python, Pandas for
tables, Pydantic for configuration checks, NumPy for seeded random choices,
and PyYAML to read the configuration.

## Generate all eight datasets

There is not a separate installed command such as `bank-risk-data generate`.
Run the pipeline through Python’s interactive prompt so you can see and
inspect the returned result:

```powershell
uv run python -i
```

At the `>>>` prompt, enter:

```python
from bank_risk_data.config import load_generation_config
from bank_risk_data.pipeline import generate_raw_and_curated_datasets

config = load_generation_config("config/generation_config.yaml")
result = generate_raw_and_curated_datasets(config)

print({name: len(frame) for name, frame in result.raw_datasets.as_ordered_dict().items()})
print({name: len(frame) for name, frame in result.curated_datasets.as_ordered_dict().items()})
print("duplicate rows removed:", result.duplicate_transaction_rows_removed)
print("invalid customer references quarantined:", result.invalid_customer_reference_rows_quarantined)
```

The call reads the YAML settings, generates the datasets in dependency order,
adds the configured raw defects, curates the data, writes CSV files, validates
them, and writes three JSON reports. It returns the raw and curated tables as
Pandas DataFrames. The exact fields in the returned `CurationResult` are
defined in the code; the CSV files are the durable outputs.

## What each Python module does

The full pipeline is the recommended way to create a complete output set.
These are the main modules it calls, in order:

| Module | Main function | Job |
| --- | --- | --- |
| `config.py` | `load_generation_config(...)` | Read YAML and validate settings. |
| `pipeline.py` | `generate_all_datasets(config)` | Build all eight in-memory datasets without writing files. |
| `generators/customers.py` | `generate_customers(config, rng)` | Create customers. |
| `generators/loans.py` | `generate_loans(customers, config, rng)` | Create loans linked to customers. |
| `generators/loan_history.py` | `generate_loan_history(loans, customers, config, rng)` | Coordinate repayment rows, monthly snapshots, and derived loan performance. |
| `generators/transaction_stage.py` | `generate_transaction_monitoring(customers, config, rng)` | Create transactions and the 15 rule records. |
| `generators/alert_investigation_stage.py` | `generate_alerts_and_investigations(...)` | Evaluate rules, create linked alerts, and select investigation records. |
| `defects.py` and `curation.py` | `inject_raw_data_quality_defects(...)`, `curate_datasets(...)` | Add the four planned raw issues, then apply the documented cleaning choices. |
| `outputs.py` | `write_curation_outputs(...)` | Save raw, curated, and rejected CSV files. |
| `validation.py` and `reporting.py` | `validate_curated_datasets(...)`, `build_reports(...)` | Check datasets and prepare JSON reports. |
| `pipeline.py` | `generate_raw_and_curated_datasets(config)` | Run the full file-producing process, including validation and reports. |

The `rng` argument is a NumPy random generator initialized from the configured
seed by the pipeline. Individual generator functions need their input tables
and this generator, so they are useful for learning or focused tests but are
not independent shell commands. For the full in-memory generation only, run
`generate_all_datasets(config)` from the interactive prompt; use
`generate_raw_and_curated_datasets(config)` to create the files and reports.

To leave the interactive prompt, enter `exit()`.

## Output locations

```text
data/
├── raw/          # eight core CSVs, including intentional defects
├── processed/    # eight curated core CSVs
├── rejected/     # invalid-reference transaction rows kept for review
└── reports/      # validation, data-quality, and generation-summary JSON
```

Generated data is ignored by Git. To use another output folder, pass it as the
second function argument, for example:

```python
result = generate_raw_and_curated_datasets(config, "./example-output")
```

## Refresh reports without generating again

If the raw and curated CSVs already exist, use the report-only function:

```python
from bank_risk_data.pipeline import validate_and_report_existing_outputs

reports = validate_and_report_existing_outputs(config)
print(reports.validation.overall_status)
```

This reads the existing output files and rewrites reports under
`data/reports/`. It does not regenerate or alter the datasets.

## Run the automated tests

From PowerShell at the repository root:

```powershell
uv run pytest -q
```

Pytest reports passed and failed checks. A passing test run means the tested
code behaviors met their assertions; it does not establish that the synthetic
assumptions represent a real bank or prove that a real-world monitoring
system would detect crime.

## Change an assumption

Generation settings are in `config/generation_config.yaml`. Edit settings
there, then rerun the full generation function. The project seed is 42 by
default. A fixed seed makes the random choices repeatable when the code and
configuration have not changed. If you change a setting, the output may also
change. Read [assumptions and limitations](assumptions-and-limitations.md)
before interpreting the numbers.

## What a beginner should be able to explain

- The YAML file holds the chosen dates, counts, rates, and synthetic defaults.
- `load_generation_config` checks those settings before generation.
- The pipeline creates linked Pandas tables in order, then writes raw,
  curated, rejected, and report files.
- A seed makes random sampling repeatable; it does not make the assumptions
  realistic.
- Reports show actual counts and validation evidence, so an approximate target
  can be compared with what the rules and histories really produce.
