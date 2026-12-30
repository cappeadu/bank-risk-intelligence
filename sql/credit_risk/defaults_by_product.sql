SELECT
    loan_product_type,
    COUNT(*) AS loan_count,
    SUM(CASE WHEN default_flag = 1 THEN 1 ELSE 0 END) AS defaulted_loan_count,
    ROUND(
        100.0 * SUM(CASE WHEN default_flag = 1 THEN 1 ELSE 0 END) / COUNT(*),
        2
    ) AS default_rate_percent
FROM loans
GROUP BY loan_product_type
ORDER BY default_rate_percent DESC, loan_count DESC, loan_product_type;
