SELECT
    alert_id,
    alert_timestamp,
    customer_id,
    rule_id,
    severity,
    alert_status
FROM alerts
ORDER BY alert_timestamp DESC, alert_id
LIMIT 20;
