# Payment events, contract 3

All amounts are integer units of the same currency. Each captured payment
belongs to one order. One payment can have several refund operations.

A payment_captured event carries order_id and payment_id. A refund_completed
event records successful money movement and carries payment_id and
refund_operation_id. A refund_requested event signals intent before completion.
Event IDs identify envelopes. Delivery IDs identify broker deliveries. Preserve
delivery IDs for tracking and use refund_operation_id for operation identity.
