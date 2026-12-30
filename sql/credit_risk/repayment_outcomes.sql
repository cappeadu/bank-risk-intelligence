SELECT
    repayment_status,
    COUNT(*) AS scheduled_instalment_count,
    ROUND(SUM(scheduled_amount), 2) AS scheduled_gbp,
    ROUND(SUM(amount_paid), 2) AS paid_gbp,
    ROUND(AVG(days_late), 2) AS average_days_late
FROM repayments
GROUP BY repayment_status
ORDER BY scheduled_instalment_count DESC, repayment_status;
