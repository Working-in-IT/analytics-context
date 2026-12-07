-- report model revision 7
SELECT COUNT(DISTINCT order_id) AS paid_orders
FROM approved_payments
WHERE payment_status = 'completed';
