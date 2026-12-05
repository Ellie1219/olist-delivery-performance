-- Monthly delivery KPIs (2017 onwards; 2016 has only a few hundred orders)
SELECT DATE_TRUNC('month', purchased_at)                AS month,
       COUNT(*)                                         AS orders,
       ROUND(AVG(is_late::INT) * 100, 1)                AS late_pct,
       ROUND(AVG(seller_missed_handoff::INT) * 100, 1)  AS missed_handoff_pct,
       ROUND(MEDIAN(seller_days), 1)                    AS median_seller_days,
       ROUND(MEDIAN(carrier_days), 1)                   AS median_carrier_days,
       ROUND(AVG(promised_days), 1)                     AS avg_promised_days,
       ROUND(AVG(review_score), 2)                      AS avg_review
FROM fact_orders
WHERE purchased_at >= '2017-01-01'
GROUP BY 1
ORDER BY 1;
