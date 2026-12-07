-- Model revision net-r7. Inputs: charge-r3 and refund-r2.
SELECT c.operation_date_utc, c.region_code,
       c.captured_cents - COALESCE(r.refunded_cents, 0) AS net_revenue_cents
FROM charge_daily_r3 AS c
LEFT JOIN refund_daily_r2 AS r
  ON c.operation_date_utc = r.operation_date_utc
 AND c.region_code = r.region_code;
