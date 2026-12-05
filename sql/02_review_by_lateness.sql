-- How review scores change with delivery timing (days early < 0 < days late)
SELECT CASE
         WHEN days_late <= -14 THEN '01: 14+ days early'
         WHEN days_late <=  -7 THEN '02: 7-13 days early'
         WHEN days_late <=   0 THEN '03: 0-6 days early'
         WHEN days_late <=   3 THEN '04: 1-3 days late'
         WHEN days_late <=   7 THEN '05: 4-7 days late'
         ELSE                       '06: 8+ days late'
       END                                              AS delivery_timing,
       COUNT(*)                                         AS orders,
       ROUND(AVG(review_score), 2)                      AS avg_review,
       ROUND(AVG(CASE WHEN review_score = 1 THEN 1 ELSE 0 END) * 100, 1) AS pct_one_star
FROM fact_orders
WHERE review_score IS NOT NULL
GROUP BY 1
ORDER BY 1;
