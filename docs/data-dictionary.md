# Data dictionary

This guide describes the columns in the eight core CSV files. An ID is a
fictional identifier used to connect records. Dates and amounts are generated
for this learning project; they do not describe real customers or bank
operations.

## 1. Customers — `customers.csv`

One row represents one fictional customer. `customer_id` is the primary key.

| Column | Meaning |
| --- | --- |
| `customer_id` | Unique customer reference. |
| `date_of_birth` | Fictional date of birth. |
| `age` | Age on the reporting-period end date. |
| `gender` | Synthetic gender category. |
| `region` | UK region assigned to the customer. |
| `postcode_area` | Fictional or generalized postcode area, not a full address. |
| `employment_status` | Synthetic employment category; some raw rows are deliberately blank. |
| `occupation_group` | Broad synthetic occupation category. |
| `annual_income` | Synthetic annual income in GBP; some raw rows are deliberately blank. |
| `customer_segment` | Demonstration customer segment. |
| `customer_since` | Date the synthetic customer relationship began. |
| `onboarding_channel` | Demonstration channel through which the customer joined. |
| `kyc_status` | Synthetic status for identity checks (KYC means “know your customer”). |
| `pep_flag` | Whether the synthetic profile is marked as a politically exposed person (PEP). |
| `sanctions_screening_status` | Synthetic outcome category for sanctions screening. |
| `customer_status` | Synthetic relationship status, such as active or inactive. |
| `risk_rating` | Demonstration customer-risk category, not a real bank decision. |
| `primary_account_id` | Fictional account reference associated with the customer. |
| `created_at` | Timestamp when the synthetic row was created. |

## 2. Loans — `loans.csv`

One row represents a fictional loan contract and its position at the end of
the reporting period. `loan_id` is the primary key; `customer_id` links to a
customer.

| Column | Meaning |
| --- | --- |
| `loan_id` | Unique loan reference. |
| `customer_id` | Customer who holds the loan. |
| `loan_product_type` | Synthetic loan product category. |
| `loan_amount` | Original principal amount in GBP. |
| `annual_interest_rate` | Annual interest rate used by the demonstration loan calculation. |
| `loan_term_months` | Contract length in months. |
| `origination_date` | Date the loan began. |
| `maturity_date` | Contractual end date. |
| `monthly_installment` | Scheduled monthly payment in GBP. |
| `loan_purpose` | Synthetic stated purpose category. |
| `loan_status` | Demonstration status at the reporting-period end. |
| `outstanding_balance` | Estimated unpaid loan balance at the reporting-period end, in GBP. |
| `total_amount_repaid` | Total amount paid toward the loan in the generated history, in GBP. |
| `days_past_due` | Current days past due (DPD) at the reporting-period end. |
| `default_flag` | True if the loan history reaches at least 90 DPD. |
| `default_date` | First date the generated history reaches the 90-DPD default threshold; blank otherwise. |
| `created_at` | Timestamp when the synthetic row was created. |

## 3. Repayments — `repayments.csv`

One row represents one scheduled instalment and its simulated payment outcome.
`repayment_id` is the primary key; `loan_id` links to a loan.

| Column | Meaning |
| --- | --- |
| `repayment_id` | Unique scheduled repayment reference. |
| `loan_id` | Loan to which this instalment belongs. |
| `scheduled_due_date` | Contractual date the payment is due. |
| `actual_payment_date` | Simulated payment date; blank when no payment is recorded. |
| `scheduled_amount` | Amount due in GBP. |
| `amount_paid` | Amount paid in GBP, which may be zero or partial. |
| `repayment_status` | Generated outcome such as paid, partial, late, or missed. |
| `days_late` | Days between due date and payment date; blank when not paid. |
| `payment_method` | Synthetic payment method category. |
| `created_at` | Timestamp when the synthetic row was created. |

## 4. Loan monthly snapshots — `loan_monthly_snapshots.csv`

One row represents a loan’s position at a month end during its observable
history. `snapshot_id` is the primary key. The pair `loan_id` and
`snapshot_date` must be unique.

| Column | Meaning |
| --- | --- |
| `snapshot_id` | Unique monthly snapshot reference. |
| `loan_id` | Loan being described. |
| `snapshot_date` | Month-end date for this position. |
| `opening_balance` | Balance at the start of the snapshot period, in GBP. |
| `closing_balance` | Balance at the end of the snapshot period, in GBP. |
| `scheduled_payment` | Payment expected during the period, in GBP. |
| `actual_payment` | Payment received during the period, in GBP. |
| `days_past_due` | DPD recorded for this month-end. |
| `arrears_amount` | Unpaid scheduled amount represented as arrears, in GBP. |
| `repayment_status` | Summary payment status for the snapshot period. |
| `default_flag` | True from the point the loan has reached 90 or more DPD. |
| `loan_status` | Demonstration loan status at this month end. |
| `created_at` | Timestamp when the synthetic row was created. |

## 5. Transactions — `transactions.csv`

One row represents a synthetic account transaction. `transaction_id` is the
primary key; `customer_id` links to a customer. Amounts are in GBP.

| Column | Meaning |
| --- | --- |
| `transaction_id` | Unique transaction reference. |
| `customer_id` | Customer associated with the transaction. |
| `account_id` | Fictional account reference. |
| `transaction_timestamp` | Date and time the transaction occurred. |
| `transaction_type` | Type such as transfer, cash deposit, or cash withdrawal. |
| `transaction_direction` | Whether funds move into or out of the account. |
| `amount` | Transaction amount in GBP. |
| `currency` | Currency code; configured as GBP. |
| `channel` | Synthetic channel such as online, branch, or ATM. |
| `counterparty_id` | Fictional reference for the other party. |
| `counterparty_type` | Synthetic category for the other party. |
| `counterparty_country` | Country code associated with the other party. |
| `merchant_category` | Broad merchant category, when applicable. |
| `transaction_status` | Generated state such as completed, declined, or reversed. |
| `generation_scenario` | Internal label describing the synthetic pattern used to create the row; monitoring rules do not read this field. |

## 6. Monitoring rules — `monitoring_rules.csv`

One row describes one fictional demonstration rule. `rule_id` is the primary
key. The evaluator uses active rules whose effective dates include the
transaction date.

| Column | Meaning |
| --- | --- |
| `rule_id` | Unique rule reference. |
| `rule_name` | Short rule name. |
| `rule_category` | Broad type of activity the rule checks. |
| `rule_description` | Plain-language summary of the rule. |
| `threshold_value` | Configured numeric trigger value. |
| `threshold_unit` | Meaning or unit for that threshold, such as GBP, count, or days. |
| `lookback_period_hours` | Number of earlier hours considered for a time-window rule. |
| `severity` | Demonstration severity category. |
| `active_flag` | Whether the rule is enabled. |
| `effective_from` | First date on which the rule can apply. |
| `effective_to` | Last date on which it can apply; blank means no configured end date. |

## 7. Alerts — `alerts.csv`

One row represents one transaction-rule match. `alert_id` is the primary key.
`transaction_id` and `rule_id` link to the records that caused the alert. A
transaction may have more than one alert if more than one rule matches.

| Column | Meaning |
| --- | --- |
| `alert_id` | Unique alert reference. |
| `customer_id` | Customer associated with the matched transaction. |
| `transaction_id` | Transaction that triggered the rule. |
| `rule_id` | Rule that matched. |
| `alert_timestamp` | Time the rule condition became true. |
| `alert_category` | Category inherited from the rule. |
| `severity` | Demonstration severity inherited from the rule. |
| `alert_description` | Generated explanation that names the match and relevant transaction details. |
| `alert_status` | Initial workflow state; generated as new. |
| `priority_score` | Fictional numeric sorting aid derived from severity. |
| `created_at` | Timestamp when the synthetic row was created. |

## 8. Investigations — `investigations.csv`

One row represents a synthetic review record for an alert. `investigation_id`
is the primary key; `alert_id` links to one alert. An alert can have no more
than one investigation.

| Column | Meaning |
| --- | --- |
| `investigation_id` | Unique investigation reference. |
| `alert_id` | Alert selected for review. |
| `assigned_date` | Date the fictional case is assigned. |
| `investigation_start_date` | Date review begins. |
| `investigation_closed_date` | Closure date for a closed case; blank for an open case. |
| `investigation_status` | Open, in progress, or closed workflow state. |
| `investigation_outcome` | Synthetic outcome category for a closed case; blank while open. |
| `investigation_notes` | Generated text referring to the alert and transaction evidence. |
| `evidence_reviewed` | Demonstration flag indicating whether evidence was reviewed. |
| `escalation_flag` | Demonstration flag indicating escalation. |
| `investigation_duration_days` | Calendar days from review start through closure; blank while open. |
| `created_at` | Timestamp when the synthetic row was created. |

## How records connect

```mermaid
erDiagram
    CUSTOMERS ||--o{ LOANS : holds
    CUSTOMERS ||--o{ TRANSACTIONS : makes
    LOANS ||--o{ REPAYMENTS : has
    LOANS ||--o{ LOAN_MONTHLY_SNAPSHOTS : observed_as
    TRANSACTIONS ||--o{ ALERTS : triggers
    MONITORING_RULES ||--o{ ALERTS : matches
    CUSTOMERS ||--o{ ALERTS : relates_to
    ALERTS ||--o| INVESTIGATIONS : may_have
```

`||` means exactly one parent record, `o{` means zero or more related records,
and `o|` means zero or one. These are links between synthetic rows, not
real-world identity claims.
