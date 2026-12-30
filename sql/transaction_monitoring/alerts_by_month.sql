SELECT
    substr(alert_timestamp, 1, 7) AS alert_month,
    COUNT(*) AS alert_count,
    COUNT(DISTINCT transaction_id) AS distinct_transaction_count
FROM alerts
GROUP BY substr(alert_timestamp, 1, 7)
ORDER BY alert_month;
