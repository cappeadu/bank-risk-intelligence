SELECT 'customers' AS dataset, COUNT(*) AS row_count FROM customers
UNION ALL
SELECT 'loans', COUNT(*) FROM loans
UNION ALL
SELECT 'repayments', COUNT(*) FROM repayments
UNION ALL
SELECT 'loan_monthly_snapshots', COUNT(*) FROM loan_monthly_snapshots
UNION ALL
SELECT 'transactions', COUNT(*) FROM transactions
UNION ALL
SELECT 'monitoring_rules', COUNT(*) FROM monitoring_rules
UNION ALL
SELECT 'alerts', COUNT(*) FROM alerts
UNION ALL
SELECT 'investigations', COUNT(*) FROM investigations
ORDER BY dataset;
