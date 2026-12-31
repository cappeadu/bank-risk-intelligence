SELECT
    a.alert_id,
    a.alert_timestamp,
    a.alert_category,
    a.severity,
    a.alert_status,
    a.priority_score,
    c.customer_id,
    c.customer_segment,
    r.rule_name,
    i.investigation_status
FROM alerts AS a
JOIN customers AS c ON c.customer_id = a.customer_id
JOIN monitoring_rules AS r ON r.rule_id = a.rule_id
LEFT JOIN investigations AS i ON i.alert_id = a.alert_id
ORDER BY a.alert_timestamp DESC, a.alert_id;
