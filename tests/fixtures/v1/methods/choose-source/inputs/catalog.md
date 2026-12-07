# Cedar Shop source catalog

Order Platform maintains both sources for all web and app orders.

| Source | Revision | Row grain and coverage (UTC) | Freshness | Key coverage and cost |
|---|---|---|---|---|
| Order transitions | r4 | One dated transition per order, 2026-01-01 through 2026-06-30 inclusive | Daily, current through June 30 | order_id complete, medium estimated scan |
| Current order state | r7 | One current row per order at June 30 close, prior states overwritten | Hourly, snapshot at June 30 close | order_id complete, low estimated scan |

These catalog statements describe the sources. Rows have not been independently checked.
