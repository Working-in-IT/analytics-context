# Sample store

## S1. Checkout code

Handler pseudocode.

```text
if checkout.state == "created" and capture.succeeded:
    checkout.state = "paid"
    emit("checkout_paid", checkout.id, capture.time)
```

The handler ignores retries once the state is paid. A message may be delivered more than once.

## S2. Event contract v1

checkout_created contains checkout_id, created_at and channel. checkout_paid contains checkout_id and paid_at. Both include event_id. Event times are in UTC. Retries retain the same event_id. A successful checkout creation response does not establish payment.

## S3. Daily aggregation

Deduplicate by event_id. Take the first creation and the first successful payment per checkout_id. Left join payments to creations on that key. Keep channel=web. Group by creation date in Europe/Moscow. checkouts counts all checkouts. paid_checkouts counts those paid from creation up to, but excluding, the next local midnight. The [export](weekly/daily.csv) has one row per day. The backfill schedule for late events is unknown.

## S4. BI widget “Checkout payment”

The page selects web. The widget has no additional filters. The role can see the entire web store. Weeks start on Monday and use the creation date in Europe/Moscow. The expression is `SUM(paid_checkouts) * 1.0 / NULLIF(SUM(checkouts), 0)`. The reconciliation sheet (unavailable) contains the underlying components. The data notes (unavailable) record the timing and completeness of both snapshots.

## S5. Saved SQL “Weekly conversion”, September

```sql
SELECT date_trunc('week', date) AS week_start,
       AVG(1.0 * paid_checkouts / NULLIF(checkouts, 0)) AS conversion
FROM daily_web
GROUP BY 1
```

The purpose of the old query is unknown.

## S6. Metric owner decision dated 26.10.2026

“For the weekly report, give each checkout equal weight. If a customer starts checkout at 23:58 and pays at 00:02 the next day, count that checkout only in the denominator. Handle refunds separately.” See the glossary (unavailable).
