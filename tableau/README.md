# Tableau dashboard: build spec

Four aggregated extracts feed the dashboard (`python src/export_tableau.py`). Sums are stored instead of averages so Tableau can re-aggregate correctly at any level.

| File | Grain | Use |
|---|---|---|
| `state_month.csv` | customer state × month | map, trend, KPI tiles |
| `routes.csv` | seller state → customer state (≥ 30 orders) | route table / highlight table |
| `review_by_timing.csv` | delivery-timing bucket | review cliff bar chart |
| `seller_watchlist.csv` | top 100 sellers by missed hand-offs | seller table |

## Calculated fields (on `state_month`)

```
Late rate        = SUM([late_orders]) / SUM([orders])
Missed hand-off  = SUM([missed_handoffs]) / SUM([orders])
Avg review       = SUM([review_points]) / SUM([reviews])
Avg delivery days= SUM([total_delivery_days]) / SUM([orders])
Avg promise days = SUM([total_promised_days]) / SUM([orders])
Freight share    = SUM([freight]) / (SUM([freight]) + SUM([item_value]))
```

Set `country` to geographic role *Country/Region* and `state` to *State/Province*.

## Layout (one dashboard, 1200 × 850)

**Title:** "Where Olist deliveries run late, and what it costs"

**Top row, four KPI tiles:** Late rate (6.8%) · Avg review on time vs late (4.3 vs 2.3) · SP + RJ share of late orders (51%) · Sellers behind half of missed hand-offs (83)

**Left: filled map of Brazil** coloured by `Late rate` (sequential white → `#d9534f`), tooltip with orders, late rate, avg review, avg delivery vs promise days. Clicking a state filters the trend and route views (dashboard action).

**Right, top: monthly trend.** `month` (continuous) vs `Late rate`, single blue line `#257de0`; annotate Nov 2017 and Mar 2018.

**Right, bottom: review cliff.** `review_by_timing`: bars of `avg_review` by `delivery_timing`, early buckets grey, late buckets red.

**Bottom: two tables side by side.**
- Routes: highlight table `seller_state` × `customer_state`, colour = late rate, label = orders.
- Seller watchlist: rank, seller (shortened id), state, orders, missed hand-offs, late rate.

**Caption:** "Olist public e-commerce data, delivered orders Jan 2017 – Aug 2018. Late = delivered after the date promised at purchase."
