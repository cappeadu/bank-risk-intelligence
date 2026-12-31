SELECT
    l.loan_id,
    l.loan_product_type,
    l.loan_amount,
    l.annual_interest_rate,
    l.loan_term_months,
    l.origination_date,
    l.loan_status,
    l.outstanding_balance,
    l.days_past_due AS latest_days_past_due,
    l.default_flag,
    l.default_date,
    s.snapshot_date,
    s.closing_balance,
    s.days_past_due,
    s.arrears_amount,
    s.repayment_status
FROM loans AS l
LEFT JOIN loan_monthly_snapshots AS s ON s.loan_id = l.loan_id
WHERE l.customer_id = :customer_id
ORDER BY l.origination_date DESC, l.loan_id, s.snapshot_date;
