WITH investigation_counts AS (
    SELECT
        COUNT(*) AS investigated_alert_count,
        SUM(CASE WHEN investigation_status = 'Closed' THEN 1 ELSE 0 END)
            AS closed_count,
        SUM(CASE WHEN investigation_status IN ('Open', 'In progress') THEN 1 ELSE 0 END)
            AS open_or_in_progress_count
    FROM investigations
)
SELECT
    (SELECT COUNT(*) FROM alerts) AS total_alert_count,
    investigated_alert_count,
    (SELECT COUNT(*) FROM alerts) - investigated_alert_count
        AS alerts_without_investigation,
    ROUND(
        100.0 * investigated_alert_count / NULLIF((SELECT COUNT(*) FROM alerts), 0),
        2
    ) AS investigation_coverage_percent,
    closed_count,
    open_or_in_progress_count
FROM investigation_counts;
