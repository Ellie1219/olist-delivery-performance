-- Sellers who most often hand parcels to the carrier after the agreed shipping deadline.
-- Cumulative share is computed over ALL sellers; the list shows the top 100.
WITH s AS (
    SELECT seller_id,
           ANY_VALUE(seller_state)                       AS seller_state,
           COUNT(*)                                      AS orders,
           SUM(seller_missed_handoff::INT)               AS missed_handoffs,
           ROUND(AVG(seller_missed_handoff::INT), 3)     AS miss_rate,
           ROUND(AVG(is_late::INT), 3)                   AS late_rate,
           ROUND(MEDIAN(seller_days), 1)                 AS median_days_to_ship,
           ROUND(AVG(review_score), 2)                   AS avg_review
    FROM fact_orders
    GROUP BY seller_id
),
ranked AS (
    SELECT *,
           ROW_NUMBER() OVER (ORDER BY missed_handoffs DESC, seller_id) AS rank,
           ROUND(SUM(missed_handoffs) OVER (ORDER BY missed_handoffs DESC, seller_id
                                            ROWS UNBOUNDED PRECEDING) * 1.0
                 / SUM(missed_handoffs) OVER (), 3)                    AS cumulative_share_of_misses
    FROM s
)
SELECT * FROM ranked WHERE rank <= 100 ORDER BY rank;
