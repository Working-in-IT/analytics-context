-- SQLite. Buyer-count ETL revision 3. payments has one row per payment_id.
-- eligible_buyer is an application-defined function. Its definition and observations are unavailable.
-- Four of five archived jobs also reference eligible_buyer.
SELECT COUNT(DISTINCT buyer_id) AS buyer_count
FROM payments
WHERE status IN ('captured')
  AND eligible_buyer(buyer_id) = 1;
