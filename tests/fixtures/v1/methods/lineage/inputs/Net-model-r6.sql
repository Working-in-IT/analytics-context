-- Model revision net-r6. Bound charge input: charge-r3.
-- Refund input: refund_stage_r1, whose model definition is unavailable.
SELECT operation_date_utc, region_code,
       captured_cents - opaque_refund_total('refund_stage_r1', operation_date_utc, region_code)
         AS net_revenue_cents
FROM charge_daily_r3;
