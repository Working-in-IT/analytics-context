# Original weekly definitions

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
