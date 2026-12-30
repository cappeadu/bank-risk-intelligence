# Assumptions and limitations

This project is a learning demonstration. Its records, rule thresholds, risk
labels, outcomes, and dates are synthetic. They are not bank policy, financial
crime evidence, or estimates of real customer behavior.

## Fixed project settings

| Setting | Value |
| --- | --- |
| Institution | Fictional UK retail bank |
| Currency | GBP |
| Reporting period | 1 January 2024 to 31 December 2025 |
| Loan origination period | 1 January 2022 to 31 December 2025 |
| Snapshot timing | Month end |
| Default seed | 42 |
| Core dataset count | Eight |

The YAML config sets targets of 5,000 customers, 10,000 loans, about 100,000
repayments, about 200,000 monthly snapshots, 200,000 transactions, and 15
rules. The original brief also gave approximate expectations of 5,000 alerts
and 3,500 investigations. After review, alerts and investigations were made
derived outputs rather than fixed quotas: the generator retains every match
from rule evaluation, then selects investigations using the configured rates.
This preserves the link between the data and its generated alerts.

## Explicit defaults added for demonstration

Where the specification did not give a numeric distribution or threshold,
editable synthetic defaults were added to the YAML configuration. These
include customer profile mixes, loan product and purpose mixes, repayment
behavior, transaction activity and scenario proportions, monitoring-rule
thresholds, and investigation workflow timing and outcomes. The YAML file is
the current source of these values. They are openly labeled as synthetic
defaults so readers can change and study them.

The 15 monitoring rules are deterministic demonstrations. They check amounts,
counts, time windows, counterparties, geographic patterns, and transaction
status. Some rules include supporting context such as minimum prior history.
They do not identify actual criminal intent. The transaction scenario label
is present for data-generation analysis, but the rule evaluator does not use
it to decide whether to create an alert.

## Loan history and default

Repayment rows are generated from each loan’s observable scheduled history,
not by drawing a fixed number of rows to hit the approximate 100,000 target.
With the checked seed-42 configuration, this produces 171,656 repayments.
That count is outside the configured approximate range and is reported as a
warning. The project has retained this schedule-based behavior; no repayment
rows are discarded or fabricated just to force the target.

Snapshots are emitted only for observable loan months through the reporting
cutoff. The current seed-42 run has 196,962 snapshots, inside the configured
5% tolerance around 200,000.

Default is derived from the repayment and snapshot history. A loan is in
default once the generated history reaches 90 or more days past due. A loan
does not default merely because one payment is missed. The first snapshot
that reaches the threshold supplies the derived default date.

## Alerts and investigations

Every alert is backed by a matching transaction and an evaluated rule. One
transaction can match multiple rules, so it can create multiple alerts. No
alerts are randomly removed to force the original approximate alert target.
With the current seed-42 data, all rule evaluation produces 14,130 alerts.

The configured 70% investigation rate selects 9,891 alerts for investigation.
The configured 80% closed share yields 7,913 closed records and 1,978 open or
in-progress records. These are demonstration workflow proportions, not real
case volumes or closure rates. Open cases have no closure date, outcome, or
duration. A generated outcome is a synthetic label, not a finding about a
person.

## Raw defects and cleaning choices

The pipeline deliberately creates four defects in raw files:

| Raw issue | Detection and handling |
| --- | --- |
| 1% missing employment status | Detected and retained as null in curated customer data. |
| 2% missing annual income | Detected and retained as null in curated customer data. |
| 0.1% duplicated transaction rows/IDs | Exact copies are detected and one copy retained. If rows with one ID disagree, the pipeline stops for review. |
| 0.05% invalid transaction customer references | Detected and excluded from curated transactions; rows are preserved under `data/rejected/`. |

Null means a value is absent; it does not mean zero or “no.” Known allowed
nulls are treated differently from missing required IDs or broken references.
The rejected rows are a review file and do not create a ninth core dataset.

## Reproducibility and interpretation

The configured seed controls the random generator. With the same seed,
configuration, code version, and library behavior, generation is intended to
produce the same results. A changed configuration or code can change outputs
even when the seed remains 42.

Validation passing means the generated files agree with the checks implemented
for this project. It does not mean that the rules are effective in a real
financial institution, that an alert proves wrongdoing, or that customer risk
labels are appropriate for real decisions. An authorised human would need to
review evidence and make any real decision; this demonstration does not make
those decisions.

## Terms in plain language

| Term | Meaning here |
| --- | --- |
| **Raw data** | The generated files before the deliberate data-quality problems are cleaned. |
| **Curated data** | Files after the documented cleaning decisions, ready for later project work. |
| **Primary key** | A column that uniquely identifies a row, such as `customer_id`. |
| **Foreign key** | An ID that points to a row in another dataset, such as a loan’s `customer_id`. |
| **DPD** | “Days past due”: how many days a scheduled payment is overdue. |
| **Default** | In this project, the derived loan state reached at 90 or more DPD. |
| **Monitoring rule** | A configured condition checked against transactions and their history. |
| **Alert** | A record created when a transaction and rule meet that condition; it asks for review. |
| **Investigation** | A synthetic review workflow record attached to an alert. |
| **Quarantine** | A separate place to preserve rejected rows for inspection rather than silently deleting them. |
| **Seed** | A starting value for repeatable random choices. |
| **Synthetic** | Artificially generated for demonstration, with no real customer record as its source. |
