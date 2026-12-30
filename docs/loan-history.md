# Loan repayments and monthly history

This guide explains the second generation stage: turning loan contracts into
repayment records, month-end snapshots, and loan-level performance fields.

## Where this stage fits

```text
customers + loan contracts
            ↓
     repayment simulation
            ↓
   month-end snapshots
            ↓
 loan status and default fields
```

This stage uses the generated customers and loan contracts. It produces three
core datasets: `repayments`, `loan_monthly_snapshots`, and completed `loans`.
It does not create CSV files by itself. The later pipeline stage will connect
these in-memory generators to the project’s output folders.

## What a repayment row means

There is one repayment row for each contractual instalment due on or before
31 December 2025. The first due date is one calendar month after origination.
Later due dates keep the same day of month where possible; if a month is shorter,
the due date uses that month’s last day.

For each due date, the generator simulates an outcome. If money arrives, it is
applied to the oldest unpaid instalment first. Within an instalment, interest is
paid before principal. That keeps payment allocation consistent when a customer
has missed or partly paid an earlier instalment.

`amount_paid` is the total amount allocated to that scheduled instalment by the
reporting cutoff. `actual_payment_date` is the latest date on which money was
allocated to that instalment. It is empty when no money was allocated. A row may
be marked `Partially paid` and still have an actual payment date because some,
but not all, of the due amount was paid.

The generator does not collect more than the loan’s remaining scheduled dues. If
another payment clears an instalment before a delayed payment event arrives, the
delayed event is limited to what is still owed. As a result, a repayment row
cannot report more than its scheduled amount.

## Synthetic payment behavior

The editable assumptions are in `config/generation_config.yaml` under
`repayment_generation`. The four behavior profiles are assigned to loans in
these proportions:

| Profile | Share of loans |
| --- | ---: |
| Stable | 70% |
| Occasional delay | 15% |
| Financial pressure | 10% |
| Persistent arrears | 5% |

Each profile has the configured probabilities for on-time, late, partial, or
missed payments. The monthly payment divided by monthly income plus £500 is the
payment-burden measure. A higher burden shifts the probability weights away
from on-time payments and toward the other outcomes. It does not guarantee that
a customer will miss a payment.

Late and partial payments are delayed by a random 1–30 days. A partial payment
is a random 10–90% of the instalment. These are demonstration assumptions, not
estimates of real bank customer behavior. Payment methods are also assigned
using the synthetic distribution in YAML.

## What a snapshot means

A snapshot is a month-end picture of one loan. The history starts at the
month-end of origination and continues through the reporting cutoff, including
months before January 2024. Pre-reporting history is needed to identify when a
loan first crossed the default threshold. The month in which a loan settles is
included; later snapshots stop.

- **Opening balance** is principal outstanding at the start of that month.
- **Closing balance** is principal outstanding at month-end.
- **Scheduled payment** is the sum of instalments due in that calendar month.
- **Actual payment** is the sum of payment events received in that month.
- **Arrears amount** is the remaining unpaid amount across due instalments.
- **Days past due (DPD)** counts from the oldest instalment that still has an
  unpaid amount to the snapshot date. DPD is zero when nothing is overdue.

Snapshot repayment status uses these meanings:

- `Current`: no unpaid amount remains.
- `Partially paid`: at least one overdue instalment has some money applied and
  still has a balance remaining.
- `Late`: an unpaid instalment is less than 30 days past its due date.
- `Unpaid`: an unpaid instalment is at least 30 days past its due date.

These labels describe the generated history; they are not a bank’s servicing
policy.

## Default and loan status

Default is reached when a month-end snapshot shows 90 or more days past due.
`default_date` is the first snapshot date at or above 90 DPD. Once reached,
`default_flag` remains true in later snapshots and in the loan row, even if the
loan later becomes current or settles.

The latest snapshot supplies the loan’s current `loan_status`, outstanding
principal, and DPD as at 31 December 2025. The status is `Defaulted` when the
latest DPD is at least 90, `Settled` when principal and arrears are both zero,
and otherwise `Active`. Write-offs are not simulated in this version.

## Run and verify this stage

The standalone command-line generator is planned after the dataset generators
are connected into the complete pipeline. For now, the stage can be run through
the project tests:

```powershell
uv run pytest tests/data_generation/test_loan_history.py
```

The tests create data in memory; they do not write generated customer or loan
data to disk. The stage function is
`bank_risk_data.generators.loan_history.generate_loan_history`. It accepts
loan contracts, customers, validated YAML settings, and a NumPy random
generator. Use `numpy.random.default_rng(config.project.random_seed)` to keep
the run reproducible.

To call the stage interactively, start `uv run python` and paste:

```python
import numpy as np

from bank_risk_data.config import load_generation_config
from bank_risk_data.generators.customers import generate_customers
from bank_risk_data.generators.loan_history import generate_loan_history
from bank_risk_data.generators.loans import generate_loans

config = load_generation_config("config/generation_config.yaml")
rng = np.random.default_rng(config.project.random_seed)
customers = generate_customers(config, rng)
loan_contracts = generate_loans(customers, config, rng)
history = generate_loan_history(loan_contracts, customers, config, rng)

print(len(history.repayments), len(history.loan_monthly_snapshots))
```

The returned DataFrames stay in memory. This example does not write CSV files.

## Why the repayment count is above the approximate target

The specification asks for approximately 100,000 repayment rows and also says
to generate a row for each monthly contractual due date. With 10,000 loans,
terms up to 60 months, originations spanning 2022–2025, and histories through
the end of 2025, those definitions do not produce a count near 100,000. With
seed 42, the current implementation produced:

| Dataset | Target | Configured ±5% range | Actual | Result |
| --- | ---: | ---: | ---: | --- |
| Repayments | ~100,000 | 95,000–105,000 | 171,656 | Outside range |
| Monthly snapshots | ~200,000 | 190,000–210,000 | 196,962 | Within range |

The generator keeps every observed contractual due date and does not add, drop,
or sample repayment rows to force the target. The pipeline reports the count
outside the configured tolerance as a warning. This schedule-based result was
reviewed and accepted for the synthetic demonstration; the target and actual
count remain visible so later users can understand the difference.
