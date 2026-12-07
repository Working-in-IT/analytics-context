-- Model revision charge-r3. Grain: one row per region and UTC operation date.
WITH charge_stage AS (
  SELECT operation_date_utc, region_code, captured_amount_cents AS amount_cents
  FROM charge_events
  WHERE capture_status = 'completed'
)
SELECT operation_date_utc, region_code, SUM(amount_cents) AS captured_cents
FROM charge_stage
GROUP BY operation_date_utc, region_code;
