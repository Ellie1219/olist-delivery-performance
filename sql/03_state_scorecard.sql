-- Delivery scorecard by customer state, with each state's share of all late orders
SELECT customer_state,
       COUNT(*)                                             AS orders,
       ROUND(AVG(is_late::INT) * 100, 1)                    AS late_pct,
       SUM(is_late::INT)                                    AS late_orders,
       ROUND(SUM(is_late::INT) * 100.0 / SUM(SUM(is_late::INT)) OVER (), 1) AS share_of_all_late_pct,
       ROUND(MEDIAN(total_days), 1)                         AS median_delivery_days,
       ROUND(AVG(promised_days), 1)                         AS avg_promised_days,
       ROUND(MEDIAN(distance_km), 0)                        AS median_distance_km,
       ROUND(AVG(freight_share) * 100, 1)                   AS freight_pct_of_basket,
       ROUND(AVG(review_score), 2)                          AS avg_review
FROM fact_orders
GROUP BY customer_state
ORDER BY late_orders DESC;
