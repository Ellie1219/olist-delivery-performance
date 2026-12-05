"""Write small Tableau-ready extracts to tableau/ (aggregated, so they stay small)."""
from pathlib import Path

import duckdb

con = duckdb.connect("data/olist.duckdb", read_only=True)
OUT = Path("tableau"); OUT.mkdir(exist_ok=True)

extracts = {
    "state_month.csv": """
        SELECT 'Brazil' AS country, customer_state AS state,
               strftime(DATE_TRUNC('month', purchased_at), '%Y-%m-01') AS month,
               COUNT(*) AS orders, SUM(is_late::INT) AS late_orders,
               SUM(seller_missed_handoff::INT) AS missed_handoffs,
               ROUND(SUM(review_score), 0) AS review_points, COUNT(review_score) AS reviews,
               ROUND(SUM(total_days), 1) AS total_delivery_days,
               ROUND(SUM(promised_days), 1) AS total_promised_days,
               ROUND(SUM(freight_value), 2) AS freight, ROUND(SUM(item_value), 2) AS item_value
        FROM fact_orders WHERE purchased_at >= '2017-01-01'
        GROUP BY ALL ORDER BY state, month""",
    "routes.csv": """
        SELECT seller_state, customer_state, COUNT(*) AS orders, SUM(is_late::INT) AS late_orders,
               ROUND(MEDIAN(distance_km), 0) AS median_distance_km,
               ROUND(MEDIAN(carrier_days), 1) AS median_carrier_days,
               ROUND(AVG(review_score), 2) AS avg_review
        FROM fact_orders GROUP BY ALL HAVING COUNT(*) >= 30 ORDER BY orders DESC""",
    "review_by_timing.csv": open("sql/02_review_by_lateness.sql").read(),
    "seller_watchlist.csv": open("sql/04_seller_watchlist.sql").read(),
}
for name, q in extracts.items():
    d = con.sql(q).df()
    d.to_csv(OUT / name, index=False)
    print(name, len(d), "rows")
