-- SQLite. Buyer-count ETL revision 2, effective from 2026-02-01 UTC.
-- payments has one row per payment_id; a blank CSV buyer_id denotes SQL NULL.
SELECT COUNT(DISTINCT buyer_id) AS buyer_count
FROM payments
WHERE status IN ('captured', 'refunded');
