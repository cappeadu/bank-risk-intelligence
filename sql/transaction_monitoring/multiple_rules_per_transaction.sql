SELECT
    t.transaction_id,
    t.customer_id,
    t.transaction_timestamp,
    t.transaction_type,
    t.transaction_direction,
    t.amount,
    COUNT(a.alert_id) AS matching_rule_count,
    GROUP_CONCAT(a.rule_id, ', ') AS matching_rule_ids
FROM transactions AS t
JOIN alerts AS a ON a.transaction_id = t.transaction_id
GROUP BY
    t.transaction_id,
    t.customer_id,
    t.transaction_timestamp,
    t.transaction_type,
    t.transaction_direction,
    t.amount
HAVING COUNT(a.alert_id) > 1
ORDER BY matching_rule_count DESC, t.transaction_timestamp;
