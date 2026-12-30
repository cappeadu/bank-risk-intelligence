SELECT
    customer_id,
    COUNT(*) AS alert_count,
    COUNT(DISTINCT transaction_id) AS transaction_count,
    MIN(alert_timestamp) AS first_alert_timestamp,
    MAX(alert_timestamp) AS latest_alert_timestamp
FROM alerts
GROUP BY customer_id
HAVING COUNT(*) > 1
ORDER BY alert_count DESC, customer_id;
