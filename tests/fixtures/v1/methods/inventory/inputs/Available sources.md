# Source listings supplied by the owner

This includes descriptors only. No warehouse, event, repository or BI tool is connected in this exercise.

- Harbor Catalog lists `store.payments` in production and `store.payments` in staging. Production owner: Revenue Data. The production record shows a daily freshness target and lineage entry `checkout-payments`. A listing does not grant data rows.
- Checkout service links to `north-pier/checkout`, entry `payments`. Team: Store Engineering. The listing shows deployed tags `checkout-41` and `checkout-42` by environment. No checkout contents or deployments have been verified.
- Store BI shows the Refund Monitor report. The Payments and Payouts cards share a reporting model but list different defaults. Regional view is a listed role. No hidden or transient UI state was supplied.
- Checkout publishes `payment-status` contract 3 with Refund Processor listed as consumer and a seven-day retention target. Sender metadata is available. Delivery logs are missing.
- Owner guide has a dated Finance question. Ticket `NP-32` proposes cancellation reporting changes, with no evidence of deployment.
- Quay warehouse appears in the organization directory. The reporting operator has no permission to access it. Keep it unverified.
