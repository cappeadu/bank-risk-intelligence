SELECT
    snapshot_date,
    opening_balance,
    closing_balance,
    days_past_due,
    arrears_amount,
    repayment_status,
    default_flag,
    loan_status
FROM loan_monthly_snapshots
WHERE loan_id = :loan_id
ORDER BY snapshot_date;
