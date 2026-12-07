-- Input: the broker delivery export. Output: refund_widget_mart.
WITH payments AS (
    SELECT DISTINCT order_id, payment_id, amount AS payment_amount
    FROM broker_deliveries
    WHERE event_type = 'payment_captured'
),
refund_operations AS (
    SELECT refund_operation_id, payment_id, MAX(amount) AS refund_amount
    FROM broker_deliveries
    WHERE event_type = 'refund_completed'
    GROUP BY refund_operation_id, payment_id
)
SELECT p.order_id, p.payment_id, p.payment_amount,
       r.refund_operation_id, r.refund_amount
FROM payments AS p
LEFT JOIN refund_operations AS r ON p.payment_id = r.payment_id;
