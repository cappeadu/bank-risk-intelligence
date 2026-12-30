SELECT
    r.rule_id,
    r.rule_name,
    r.rule_category,
    a.severity,
    COUNT(*) AS alert_count,
    COUNT(DISTINCT a.transaction_id) AS distinct_transaction_count
FROM alerts AS a
JOIN monitoring_rules AS r ON r.rule_id = a.rule_id
GROUP BY r.rule_id, r.rule_name, r.rule_category, a.severity
ORDER BY alert_count DESC, r.rule_id, a.severity;
