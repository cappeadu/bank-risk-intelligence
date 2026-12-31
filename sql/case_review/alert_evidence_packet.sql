SELECT
    a.alert_id,
    a.alert_timestamp,
    a.alert_category,
    a.severity,
    a.alert_status,
    a.priority_score,
    a.alert_description,
    c.customer_id,
    c.customer_segment,
    c.risk_rating AS customer_demo_risk_rating,
    c.customer_status,
    c.kyc_status,
    c.pep_flag,
    t.transaction_id,
    t.transaction_timestamp,
    t.transaction_type,
    t.transaction_direction,
    t.amount,
    t.currency,
    t.channel,
    t.counterparty_country,
    r.rule_id,
    r.rule_name,
    r.rule_description,
    (SELECT COUNT(*) FROM loans AS l WHERE l.customer_id = c.customer_id)
        AS related_loan_count,
    (SELECT COUNT(*) FROM loans AS l
        WHERE l.customer_id = c.customer_id AND l.default_flag = 1)
        AS related_defaulted_loan_count
FROM alerts AS a
JOIN customers AS c ON c.customer_id = a.customer_id
JOIN transactions AS t ON t.transaction_id = a.transaction_id
JOIN monitoring_rules AS r ON r.rule_id = a.rule_id
WHERE a.alert_id = :alert_id;
