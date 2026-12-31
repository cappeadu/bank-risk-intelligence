-- A full 12-month outcome window must be observable by the reporting cutoff.
-- default_date is retained only to construct the target; it is never a feature.
SELECT
    loan_id,
    loan_product_type,
    loan_amount,
    annual_interest_rate,
    loan_term_months,
    loan_purpose,
    origination_date,
    default_date
FROM loans
WHERE date(origination_date) >= '2022-01-01'
  AND date(origination_date) <= '2024-12-31'
  AND date(origination_date, '+12 months') <= '2025-12-31'
ORDER BY origination_date, loan_id;
