# Transactions and monitoring rules

This guide explains the third generation stage. It creates customer transaction
histories and the rule catalogue that a later stage will apply to those
histories.

## Where this stage fits

```text
customers + configuration + seeded random generator
                         ↓
              synthetic transactions
                         ↓
                monitoring rules
                         ↓
     next stage: evaluate rules and create alerts
```

This stage returns two Pandas DataFrames in memory. It does not write CSV files,
evaluate rules, or create alerts. The later raw-data stage will add the agreed
transaction defects; this stage returns clean synthetic records.

## What one transaction records

Each row follows the transaction schema in the project specification:

| Field | Plain-language meaning |
| --- | --- |
| `transaction_id` | Stable unique transaction reference. |
| `customer_id` | Customer whose account the transaction uses. |
| `account_id` | That customer's synthetic primary account reference. |
| `transaction_timestamp` | Date and time inside the 2024–2025 reporting period. |
| `transaction_type` | Transfer, cash withdrawal, cash deposit, card payment, direct debit, or other. |
| `transaction_direction` | Credit means money enters the account; debit means it leaves. |
| `amount` | Positive transaction amount in GBP. Direction carries the in/out meaning. |
| `currency` | `GBP` for every record. |
| `channel` | Mobile, online, branch, ATM, or card. |
| `counterparty_id` | Synthetic reference for the person or organisation on the other side. |
| `counterparty_type` | Individual, business, or other. |
| `counterparty_country` | Synthetic country code associated with the counterparty. |
| `merchant_category` | Category for card purchases; empty for other transaction types. |
| `transaction_status` | Completed, declined, or reversed. |
| `generation_scenario` | Generator-only label showing which synthetic pattern created the row. |

`generation_scenario` is required by the supplied specification. It helps check
whether later monitoring rules notice patterns that were intentionally added.
It is not a fraud label and must not be used as an input feature when training a
model to detect unusual activity.

## Ordinary and unusual activity

The editable settings live under `transaction_generation` in
`config/generation_config.yaml`. The demonstration defaults allocate the exact
200,000 rows like this:

| Scenario | Share | Rows | How it is represented |
| --- | ---: | ---: | --- |
| `normal_activity` | 97.0% | 194,000 | Varied amounts based partly on customer income, transaction types, channels, counterparties, countries, and statuses. |
| `high_value_transfer` | 0.8% | 1,600 | One large outgoing transfer per selected customer. Its amount exceeds the high-value rule and the synthetic customer baseline. |
| `rapid_movement` | 0.6% | 1,200 | Twenty transfers per customer inside a 60-minute window; half of the groups are incoming and half outgoing. |
| `cash_intensive` | 0.5% | 1,000 | Five cash transactions per customer inside a 24-hour window: three deposits and two withdrawals, each above its configured high-value cash rule. |
| `geographic_change` | 0.4% | 800 | A transfer to the configured unusual country, `DE` by default. |
| `structuring_pattern` | 0.4% | 800 | Five cash deposits per customer, each below £9,500 and together at least £10,000. |
| `dormant_account_activity` | 0.3% | 600 | Two completed transfers for a dormant customer, separated by more than 180 days. A prior transaction is placed before the first inactivity gap. |

These are synthetic demonstration proportions, not estimates of real customer
behaviour. The total of the shares must equal 100%. The configured scenario row
counts must divide evenly into the sequence sizes above so that a sequence is
not cut off halfway through.

The ordinary transaction amount is generated from a log-normal distribution.
Its median is adjusted using income, so customers with different incomes have
different synthetic spending levels. Most ordinary transactions use one of
five preferred counterparties assigned to that customer. The remaining
transactions can use any counterparty in a fixed synthetic registry. This
creates repeat activity while keeping counterparty IDs, types, and countries
consistent. Transaction timestamps are sampled throughout the reporting period.

The unusual rows are created as customer-level sequences where the scenario
needs a sequence. This matters because five events belonging to one customer in
an hour can be tested as rapid movement; five unrelated one-off events cannot.

## Monitoring-rule defaults

The table contains the 15 rule concepts from the specification. Their initial
thresholds are made explicit below and are editable in YAML. They are fictional
test values, not actual bank controls, policy, or regulatory thresholds.

| ID | Rule | Demonstration threshold | Lookback |
| --- | --- | ---: | ---: |
| RULE001 | High-value outgoing transfer | £5,000 | 24 hours |
| RULE002 | High-value cash deposit | £3,000 | 24 hours |
| RULE003 | High-value cash withdrawal | £2,000 | 24 hours |
| RULE004 | Rapid outgoing transactions | 5 transactions | 1 hour |
| RULE005 | Rapid incoming transactions | 5 transactions | 1 hour |
| RULE006 | Repeated cash deposits | 3 deposits | 24 hours |
| RULE007 | Structuring-like activity | £10,000 total; five deposits, each under £9,500 | 24 hours |
| RULE008 | Dormant account reactivation | 180 days without activity | 180 days |
| RULE009 | Unusual transaction geography | A country outside the usual domestic pattern | 1 year |
| RULE010 | Unusual transaction size | 8 times the synthetic customer baseline | 30 days |
| RULE011 | High-value international transfer | £3,000 | 24 hours |
| RULE012 | Unusual transaction frequency | At least 20 transactions | 24 hours |
| RULE013 | Multiple counterparties | 8 distinct counterparties | 24 hours |
| RULE014 | High cash activity | Cash is at least 50% of transactions | 30 days |
| RULE015 | Repeated failed transactions | 3 declined or reversed transactions | 1 hour |

The CSV table stores one main `threshold_value` and its `threshold_unit`, along
with category, description, severity, activation status, and effective dates.
Where a concept needs more than one value, the business explanation in
`rule_description` records the additional condition. Rule evaluation and alerts
are intentionally left for the next stage.

## Terms used here

| Term | Meaning |
| --- | --- |
| **Counterparty** | The person or organisation involved on the other side of a transaction. |
| **Scenario** | A deliberately generated pattern used to check whether monitoring works. It does not say that crime happened. |
| **Threshold** | A configured value that a rule compares with activity, such as an amount or transaction count. |
| **Lookback period** | How far back a future rule check examines activity. |
| **Velocity rule** | A rule that checks how many events happen within a period of time. |
| **Structuring-like** | A fictional test pattern of repeated smaller deposits. The label describes the generated pattern, not a conclusion about a customer. |

## Run this stage interactively

From the project root, start the Python session managed by `uv`:

```powershell
uv run python
```

Paste this into the Python prompt:

```python
import numpy as np

from bank_risk_data.config import load_generation_config
from bank_risk_data.generators.customers import generate_customers
from bank_risk_data.generators.transaction_stage import generate_transaction_monitoring

config = load_generation_config("config/generation_config.yaml")
rng = np.random.default_rng(config.project.random_seed)
customers = generate_customers(config, rng)
stage = generate_transaction_monitoring(customers, config, rng)

print("Transactions:", len(stage.transactions))
print(stage.transactions["generation_scenario"].value_counts().sort_index())
print("Monitoring rules:", len(stage.monitoring_rules))
print(stage.monitoring_rules[["rule_id", "rule_name", "threshold_value", "threshold_unit"]])
```

The stage order is customers → transactions → rule catalogue. The DataFrames
remain in memory. Use `exit()` to leave the Python prompt. To run the focused
automated checks instead:

```powershell
uv run pytest tests/data_generation/test_config.py tests/data_generation/test_transactions.py
```

## What the tests check

The tests check the exact row targets, transaction and rule schemas, unique
identifiers, customer/account links, dates, positive amounts, GBP currency,
configured scenario counts, generated sequence shapes, rule values copied from
configuration, and reproducibility with the same seed. These tests show that
the synthetic generator follows its configured assumptions. They do not prove
that the rules are suitable for real financial-crime decisions.
