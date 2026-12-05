-- Build the analysis model in DuckDB from the raw Olist CSVs.
-- Run from the repo root:  duckdb data/olist.duckdb < sql/01_build_model.sql

CREATE OR REPLACE TABLE orders    AS SELECT * FROM read_csv_auto('data/raw/olist_orders_dataset.csv');
CREATE OR REPLACE TABLE items     AS SELECT * FROM read_csv_auto('data/raw/olist_order_items_dataset.csv');
CREATE OR REPLACE TABLE payments  AS SELECT * FROM read_csv_auto('data/raw/olist_order_payments_dataset.csv');
CREATE OR REPLACE TABLE reviews   AS SELECT * FROM read_csv_auto('data/raw/olist_order_reviews_dataset.csv');
CREATE OR REPLACE TABLE customers AS SELECT * FROM read_csv_auto('data/raw/olist_customers_dataset.csv', types={'customer_zip_code_prefix': 'VARCHAR'});
CREATE OR REPLACE TABLE sellers   AS SELECT * FROM read_csv_auto('data/raw/olist_sellers_dataset.csv',   types={'seller_zip_code_prefix': 'VARCHAR'});
CREATE OR REPLACE TABLE products  AS SELECT * FROM read_csv_auto('data/raw/olist_products_dataset.csv');
CREATE OR REPLACE TABLE category_en AS SELECT * FROM read_csv_auto('data/raw/product_category_name_translation.csv');

-- One point per zip prefix (median of the many geolocation rows per prefix)
CREATE OR REPLACE TABLE zip_geo AS
SELECT LPAD(CAST(geolocation_zip_code_prefix AS VARCHAR), 5, '0') AS zip,
       MEDIAN(geolocation_lat) AS lat, MEDIAN(geolocation_lng) AS lng
FROM read_csv_auto('data/raw/olist_geolocation_dataset.csv')
WHERE geolocation_lat BETWEEN -34 AND 6 AND geolocation_lng BETWEEN -74 AND -34   -- inside Brazil
GROUP BY 1;

-- Order-level fact table: delivered orders only, one row per order
CREATE OR REPLACE TABLE fact_orders AS
WITH item_agg AS (
    SELECT order_id,
           COUNT(*)                         AS n_items,
           COUNT(DISTINCT seller_id)        AS n_sellers,
           ANY_VALUE(seller_id)             AS seller_id,        -- 98.7% of orders have one seller
           SUM(price)                       AS item_value,
           SUM(freight_value)               AS freight_value,
           MAX(shipping_limit_date)         AS shipping_limit,
           ANY_VALUE(product_id)            AS product_id
    FROM items GROUP BY order_id
),
review_agg AS (
    SELECT order_id, AVG(review_score) AS review_score,
           MAX(CASE WHEN review_comment_message IS NOT NULL THEN 1 ELSE 0 END) AS has_comment
    FROM reviews GROUP BY order_id
)
SELECT o.order_id,
       c.customer_unique_id,
       c.customer_state,
       s.seller_state,
       i.seller_id,
       COALESCE(t.product_category_name_english, p.product_category_name, 'unknown') AS category,
       o.order_purchase_timestamp                                    AS purchased_at,
       o.order_delivered_carrier_date                                AS handed_to_carrier_at,
       o.order_delivered_customer_date                               AS delivered_at,
       o.order_estimated_delivery_date                               AS promised_date,
       i.shipping_limit,
       i.n_items, i.n_sellers, i.item_value, i.freight_value,
       i.freight_value / NULLIF(i.item_value + i.freight_value, 0)   AS freight_share,
       DATE_DIFF('hour', o.order_purchase_timestamp, o.order_delivered_carrier_date) / 24.0 AS seller_days,
       DATE_DIFF('hour', o.order_delivered_carrier_date, o.order_delivered_customer_date) / 24.0 AS carrier_days,
       DATE_DIFF('hour', o.order_purchase_timestamp, o.order_delivered_customer_date) / 24.0 AS total_days,
       DATE_DIFF('day', o.order_purchase_timestamp, o.order_estimated_delivery_date)      AS promised_days,
       DATE_DIFF('day', o.order_estimated_delivery_date, CAST(o.order_delivered_customer_date AS DATE)) AS days_late,
       CAST(o.order_delivered_customer_date AS DATE) > o.order_estimated_delivery_date    AS is_late,
       o.order_delivered_carrier_date > i.shipping_limit                                  AS seller_missed_handoff,
       -- great-circle distance seller -> customer, km
       2 * 6371 * ASIN(SQRT(POW(SIN(RADIANS(gc.lat - gs.lat) / 2), 2)
             + COS(RADIANS(gs.lat)) * COS(RADIANS(gc.lat)) * POW(SIN(RADIANS(gc.lng - gs.lng) / 2), 2))) AS distance_km,
       r.review_score, r.has_comment
FROM orders o
JOIN customers c ON c.customer_id = o.customer_id
JOIN item_agg  i ON i.order_id   = o.order_id
LEFT JOIN sellers s     ON s.seller_id = i.seller_id
LEFT JOIN products p    ON p.product_id = i.product_id
LEFT JOIN category_en t ON t.product_category_name = p.product_category_name
LEFT JOIN zip_geo gc ON gc.zip = LPAD(c.customer_zip_code_prefix, 5, '0')
LEFT JOIN zip_geo gs ON gs.zip = LPAD(s.seller_zip_code_prefix, 5, '0')
LEFT JOIN review_agg r ON r.order_id = o.order_id
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
  AND o.order_delivered_carrier_date IS NOT NULL;
