# Checkout events, contract revision 4

`payment_authorized` is an issuer hold. `payment_captured` establishes the charge. Both carry `payment_id`. Transport retries retain `event_id` and get distinct delivery IDs. No consumer receipt log was supplied. The mobile contract carries `order_id` on clicks. The observed web click lacks it.
