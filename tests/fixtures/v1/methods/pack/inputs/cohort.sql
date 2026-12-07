-- Sample for the synthetic cohort comparison
SELECT order_id, paid, internal_test_cohort
FROM sample_checkout
WHERE internal_test_cohort = 'orchid-271';
