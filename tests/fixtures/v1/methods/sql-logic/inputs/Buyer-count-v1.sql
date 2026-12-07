-- SQLite. Buyer-count ETL revision 1, effective through 2026-01-31 UTC.
-- payments has one row per payment_id; a blank CSV buyer_id denotes SQL NULL.
SELECT COUNT(DISTINCT buyer_id) AS buyer_count
FROM payments
WHERE status IN ('captured');
