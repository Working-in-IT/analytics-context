# Refund metric definitions · 2026-03-01 through 2026-03-03 UTC

Refunded payments @2 counts distinct payment_id from settled payouts joined to the eligible
population by payment_id. Assign the payout to the UTC capture date of its payment. Use only
settled payouts visible in the snapshot. Multiple payouts for one payment contribute at most one.

Eligible payments @4 counts distinct payment_id for captured payments in the granted shop scope.
Group by UTC capture date when reporting daily. Exclude test payments.

Daily refund share @5 divides Refunded payments @2 by Eligible payments @4 for each UTC
capture date, returning null when the denominator is zero. Weekly mean daily refund share @5
averages those daily shares, ignoring nulls and returning null if all are null.

Window refund share @3 divides the two distinct counts recomputed once across the full
selected UTC capture window, returning null when its denominator is zero.

Unit is a fraction. These revisions record implementation for the supplied snapshot.
The metric owner has not supplied reuse approval.
