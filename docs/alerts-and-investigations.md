# Alerts and investigations

This guide explains the next generation stage in plain language. It starts with
the generated transactions and the 15 configured monitoring rules. It creates
an alert only when transaction data meets a rule, then creates investigation
records linked to a selected set of those alerts.

## Where this stage fits

```mermaid
flowchart LR
    A[Customers] --> T[Transactions]
    T --> E[Evaluate each active rule]
    R[Monitoring rules] --> E
    E -->|matching transaction and rule| AL[Alerts]
    AL --> S[Select investigation alerts with seed]
    T --> S
    S --> I[Investigations]
```

An alert is a request to review activity. It does not mean a customer has done
anything wrong. An investigation is a review record connected to one alert.

## What the code creates

### Alerts

The alert columns are:

`alert_id`, `customer_id`, `transaction_id`, `rule_id`, `alert_timestamp`,
`alert_category`, `severity`, `alert_description`, `alert_status`,
`priority_score`, and `created_at`.

Every alert keeps the ID of the transaction that triggered it and the ID of the
rule that matched. The description includes the rule name and the transaction’s
type, direction, amount, country, and time. `alert_status` starts as `New`.
The demonstration priority score comes from severity: Low 25, Medium 50,
High 75, and Critical 100. These are fictional sorting values, not a real
bank’s policy.

Rules 001–014 evaluate completed transactions. Rule 015 evaluates declined or
reversed transactions. A time-window rule creates an alert at the first
transaction that makes its condition true. It can create another alert after
the condition becomes false and later becomes true again. Different rules can
create separate alerts for the same transaction; the alert is never detached
from its rule or transaction.

The evaluator does not use the synthetic `generation_scenario` field. That
field describes how a transaction was generated for testing. It is not evidence
used by monitoring rules.

### Rule meanings used by the evaluator

| Rule | What causes a match |
| --- | --- |
| RULE001 | Completed debit transfer at or above its configured GBP threshold. |
| RULE002 | Completed cash deposit at or above its configured GBP threshold. |
| RULE003 | Completed cash withdrawal at or above its configured GBP threshold. |
| RULE004 | Configured number of completed debit transactions inside the lookback window. |
| RULE005 | Configured number of completed credit transactions inside the lookback window. |
| RULE006 | Configured number of completed cash deposits inside the lookback window. |
| RULE007 | Five completed cash deposits, each below the configured synthetic per-deposit cap, whose five amounts meet the configured total. |
| RULE008 | Completed activity following a gap of at least the configured number of days since the prior completed transaction. |
| RULE009 | A non-GB transaction after at least three earlier completed transactions in the configured one-year lookback, when at least 80% of the latest 20 earlier transactions in that lookback were GB. |
| RULE010 | Amount at least the configured multiple of the median amount from at least three earlier completed transactions in the configured lookback window. |
| RULE011 | Completed transfer outside GB at or above its configured GBP threshold. |
| RULE012 | Configured number of completed transactions inside the lookback window. |
| RULE013 | Configured number of distinct counterparties inside the lookback window. |
| RULE014 | Cash deposits and withdrawals are at least the configured share of activity in the window, with a minimum of five total transactions. |
| RULE015 | Configured number of declined or reversed transactions inside the lookback window. |

Rules 009, 010, and 014 need details beyond their single configured threshold
to avoid treating a single transaction or a country change without history as
enough context. The minimum history for RULE009 and RULE010 and the minimum
sample of five for RULE014 are documented synthetic implementation defaults.
They are not real bank policy.

### Investigations

The investigation columns are:

`investigation_id`, `alert_id`, `assigned_date`, `investigation_start_date`,
`investigation_closed_date`, `investigation_status`, `investigation_outcome`,
`investigation_notes`, `evidence_reviewed`, `escalation_flag`,
`investigation_duration_days`, and `created_at`.

Investigations are created for 70% of the alerts. The count is rounded to the
nearest whole record (half values round up). Of those investigations, 80% are
closed and the remainder are open or in progress; the closed count is rounded
the same way. With the current seed 42 run (14,270 alerts), this gives 9,989
investigations: 7,991 closed and 1,998 open or in progress. Each investigation
links to a different alert. Alert selection is uniform and without replacement,
using the shared seeded NumPy random generator. Closed cases are selected from
alerts with enough time left in the reporting period for the maximum configured
date delays.

The demo assigns a case between zero and one day after its alert, starts review
between zero and two days after assignment, and closes a closed case between
one and 60 days after review starts. Open cases can therefore have assignment
or start dates just after 31 December 2025. They have a null closure date,
outcome, and duration. Closed duration is the number of calendar days from
review start through closure. The notes name the triggering alert and
transaction and include the transaction details used as evidence.

Closed outcomes use these fictional proportions: 65% “No concern identified,”
20% “Continued monitoring,” 10% “Escalated,” and 5% “Inconclusive.” Open cases
have “Open” and “In progress” statuses at 50% each. These proportions and
outcomes make varied demo records; they are not investigative findings about
real people.

## Alert counts and investigation rates

With the current YAML configuration and seed 42, rule evaluation creates
**14,270 alerts**. There is no fixed alert-count target: every match produced by
the configured rules is retained and reported. Counts can change when the
input data, rules, or configuration change.

The largest counts are RULE009 (6,372) and RULE010 (2,367), followed by RULE011
(889). Those rules overlap with other alerts, and RULE009 also matches ordinary
international transactions when the customer’s prior history is mostly GB.
RULE015 produced no match with this seed because the generated transactions do
not deliberately create repeated failures. These are actual evaluation
results; the code does not sample away matches or add made-up alerts to hit the
target.

| Rule | Alerts |
| --- | ---: |
| RULE001 | 1,600 |
| RULE002 | 600 |
| RULE003 | 402 |
| RULE004 | 30 |
| RULE005 | 30 |
| RULE006 | 360 |
| RULE007 | 160 |
| RULE008 | 751 |
| RULE009 | 6,372 |
| RULE010 | 2,367 |
| RULE011 | 889 |
| RULE012 | 60 |
| RULE013 | 29 |
| RULE014 | 620 |
| RULE015 | 0 |
| **Total** | **14,270** |

Investigation records are derived from the alert count using the configured
70% rate and 80% closed share. The 14,270-alert result therefore produces 9,989
investigations: 7,991 closed and 1,998 open or in progress. These are synthetic
workflow proportions, not estimates of real bank staffing or case outcomes.

## Run this stage interactively

From the repository root, launch the project’s Python environment:

```powershell
uv run python -i
```

Paste these lines into the Python prompt. This builds the required customer,
transaction, and rule inputs in dependency order, then returns the alert and
investigation DataFrames in memory:

```python
import numpy as np

from bank_risk_data.config import load_generation_config
from bank_risk_data.generators.customers import generate_customers
from bank_risk_data.generators.transaction_stage import generate_transaction_monitoring
from bank_risk_data.generators.alert_investigation_stage import generate_alerts_and_investigations

config = load_generation_config("config/generation_config.yaml")
rng = np.random.default_rng(config.project.random_seed)
customers = generate_customers(config, rng)
transaction_stage = generate_transaction_monitoring(customers, config, rng)
alert_stage = generate_alerts_and_investigations(
    transaction_stage.transactions,
    transaction_stage.monitoring_rules,
    customers,
    config,
    rng,
)

print("Alerts:", len(alert_stage.alerts))
print("Investigations:", len(alert_stage.investigations))
print(alert_stage.alerts.head())
print(alert_stage.investigations.head())
```

The shared random generator is important: use it in the same order to reproduce
the same records. This stage currently returns DataFrames; it does not write
CSV files. CSV writing and the count validation report belong to the later
pipeline stage.

Run the focused tests with:

```powershell
uv run pytest tests/data_generation/test_alerts_investigations.py -q
```

Run all project tests with:

```powershell
uv run pytest -q
```

## Code map

- `generators/alerts.py`: validates inputs and evaluates all 15 rules.
- `generators/investigations.py`: selects alerts and creates dated investigation records.
- `generators/alert_investigation_stage.py`: runs those functions in the required order.
- `config/generation_config.yaml`: contains the investigation rate, closed share, and fictional workflow distributions.

## Terms

- **Monitoring rule:** a written, testable condition that can identify activity for review.
- **Alert:** a record that says a transaction matched one monitoring rule.
- **Lookback window:** how far back a rule checks activity, such as the previous 24 hours.
- **Counterparty:** the other person or organisation involved in a transaction.
- **Deduplication:** combining repeated notifications about the same activity. No cross-rule deduplication is applied in this stage because separate rules can legitimately match one transaction.
- **Synthetic:** created by code for demonstration; it does not represent a real customer or bank event.
