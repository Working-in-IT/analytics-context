-- Model revision refund-r2. Grain: one row per region and UTC operation date.
WITH refund_stage AS (
  SELECT operation_date_utc, region_code, refund_amount_cents AS amount_cents
  FROM refund_events
  WHERE refund_status = 'completed'
)
SELECT operation_date_utc, region_code, SUM(amount_cents) AS refunded_cents
FROM refund_stage
GROUP BY operation_date_utc, region_code;
