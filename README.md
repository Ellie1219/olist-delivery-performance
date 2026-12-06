# Where Olist deliveries run late, and what it costs

**Question:** Olist is a Brazilian marketplace where thousands of small sellers ship through third-party carriers. Its operations team wants fewer late deliveries and better reviews. Where do late deliveries come from, how much do they hurt, and which fixes should come first?

**Data:** the public Olist dataset: 96,469 delivered orders (Jan 2017 – Aug 2018) across 9 linked tables (orders, items, sellers, customers, reviews, payments, products, geolocation), modelled in DuckDB SQL.

**Dashboard:** [Olist delivery monitor on Tableau Public](https://public.tableau.com/app/profile/ellie1416/viz/olist_delivery_dashboard_17965501632080/Overview): a four-page monthly monitoring view (late rate against target, causes, routes, sellers), rebuilt from the data with one command.

![Review cliff](images/review_cliff.png)

## Results at a glance

| | |
|---|---|
| Orders delivered late (after the date promised at purchase) | **6.8%** (6,533 orders) |
| Average review, on time vs late | **4.3 vs 2.3** stars |
| Average promise vs actual time for on-time orders | 24 days promised, 11 days actual |
| Share of late orders going to São Paulo + Rio de Janeiro | **51%** |
| Sellers behind half of all late hand-offs to the carrier | **83** of 2,960 (2.8%) |
| Late orders caught by flagging the riskiest 10% at hand-off | **34%** (vs 20% for a simple rule) |

## What the data shows

**1. Late deliveries wreck reviews; early ones earn almost nothing.**
Orders arriving any time before the promise average 4.2–4.3 stars. Arriving 1–3 days late drops that to 3.3; 4–7 days late to 2.1, with 58% one-star reviews. Arriving two weeks early scores only 0.15 stars more than arriving just in time.
*So what:* the goal is to keep each promise, not to beat it by a wide margin.

**2. The promise is padded everywhere, but still missed where it matters.**
On-time orders take 11 days against a 24-day promise, so most customers wait for a date far later than needed. Yet 6.8% of orders still miss it. The buffer is spread evenly instead of being concentrated on the routes and periods that actually fail.

**3. Most lost days happen with the carrier.**
Late orders spend a median 26 days in transit vs 7 for on-time orders, while the seller stage is only about one day slower (3.5 vs 2.2 days).

**4. Rio de Janeiro is a last-mile problem, not a distance problem.**
São Paulo and Rio together produce 51% of late orders: São Paulo through volume (4.5% late), Rio through rate (12.1% late, 2.7× São Paulo). At the same seller-to-customer distance (300–800 km), Rio orders are late 12–15% of the time vs 3–5% for São Paulo and Minas Gerais.
*So what:* Rio needs a carrier or last-mile fix, and a longer promise until that fix is in place. Moving sellers closer would not solve it.

![Rio vs São Paulo at the same distance](images/rio_same_distance.png)

**5. A few sellers cause most late hand-offs.**
When a seller misses the agreed shipping deadline, the order is late 20.8% of the time vs 5.4% otherwise, and 28% of all late orders started with a missed deadline. Half of those misses come from 83 sellers. Bringing them to normal performance would avoid roughly 645 late orders, about 1 in 10.

![Seller concentration](images/seller_concentration.png)

**6. Lateness comes in waves.**
The late rate jumped to 12% in November 2017 (Black Friday) and 14–19% in February–March 2018, while missed seller deadlines did not rise to match. These look like carrier-capacity waves around peak periods.

![Monthly late rate](images/monthly_late_rate.png)

**7. Risky parcels can be flagged at hand-off.**
A logistic regression scored each order at the moment it reached the carrier, using only information known then: days left before the promise, distance, destination, seller speed and basket. Trained on 2017 and tested on 2018 (including the February–March wave), it reached AUC 0.75. The riskiest 10% of orders contained 34% of late deliveries, and 1 in 4 flagged orders was late (3.4× the average).

![Risk model gains](images/risk_gains.png)

## Recommendations

1. **Set promises by route and season.** Shorten the promise on reliable routes (most of São Paulo, Minas Gerais and Paraná) to compete on speed. Lengthen it for Rio, the northeast and the November and February–March peaks. The review data shows early delivery earns little, so a tighter promise costs little where it can be kept.
2. **Fix the Rio last mile with the carrier**, using the route table in the Excel workbook as the evidence base. It is the largest single source of late orders after São Paulo's volume.
3. **Run a seller hand-off programme for the 83-seller watchlist**: deadline alerts, then ranking penalties for repeat misses. Expected impact is about 1 in 10 late orders.
4. **Use the risk score for proactive messages.** Contact the riskiest 10% of orders at hand-off, before the promise is broken, instead of after the review is written.

## Key decisions and trade-offs

- **One row per order.** Items, reviews and payments are many-to-one, so they are aggregated before joining to avoid double counting. 1.3% of orders have two sellers; the order keeps one seller, a small simplification.
- **Late = after the promised date shown to the customer**, because that is what the review reacts to, not the absolute number of days.
- **Simple model over complex.** Gradient boosting looked as good in training but did worse on the 2018 test (AUC 0.72 vs 0.75); the logistic regression is also easier to explain to operations.
- **A model, compared with a rule.** The obvious rule ("least time left before the promise") catches only 20% of late orders in the top 10%, so the model earns its place.

## Limitations and next steps

- No carrier tracking events, so the model cannot see delays that start after hand-off. These would be the most valuable next feature.
- Repeat buying is rare on Olist (about 4%). First orders that arrived late came back slightly less often (3.1% vs 4.0%), but this gap may partly reflect where those customers live, so the review impact is the more reliable cost.
- Distances are straight-line between zip-prefix centroids, not road distance.

## How it's built

```
9 Olist CSVs ──► sql/01_build_model.sql (DuckDB) ──► fact_orders (one row per delivered order)
                     ├─ sql/02–05 analysis queries ──► notebooks 02–03, images/
                     ├─ src/risk_model.py          ──► notebook 04 (time-split validation)
                     ├─ src/build_excel.py          ──► excel/olist_delivery_kpis.xlsx
                     ├─ src/export_tableau.py       ──► tableau/ extracts + dashboard spec
                     └─ src/refresh_dashboard.py    ──► Tableau monitoring dashboard (.twbx)
```

| Path | What it is |
|---|---|
| `sql/01_build_model.sql` | Loads raw tables, builds zip-prefix coordinates and the order-level fact table |
| `sql/02_review_by_lateness.sql` … `05_monthly_kpis.sql` | Review cliff, state scorecard, seller watchlist, monthly KPIs |
| `notebooks/01_data_model_and_quality.ipynb` | Scope, row counts and data checks |
| `notebooks/02_delivery_and_satisfaction.ipynb` | Review impact, promise padding, repeat purchase |
| `notebooks/03_where_lateness_comes_from.ipynb` | Seller vs carrier, watchlist sizing, Rio, monthly waves |
| `notebooks/04_late_risk_model.ipynb` | Risk score at hand-off, model comparison |
| `excel/olist_delivery_kpis.xlsx` | KPI workbook: summary, monthly, state scorecard, seller watchlist (rates are live formulas) |
| `tableau/` | Aggregated extracts and dashboard spec |
| `src/dashboard_data.py`, `dashboard/build_olist.py` | Order-level tables and the four-page Tableau monitoring workbook (Overview, Customer impact, Routes & carriers, Sellers), generated from the data so every number and date updates on refresh |

## Run it

```bash
pip install -r requirements.txt
# download the Olist dataset from Kaggle and put the 9 CSVs in data/raw/
python -c "import duckdb; duckdb.connect('data/olist.duckdb').execute(open('sql/01_build_model.sql').read())"
python scripts/make_charts.py
python src/build_excel.py
python src/export_tableau.py
# monthly refresh of the monitoring dashboard (writes olist_delivery_dashboard.twbx; republish it to Tableau Public)
python src/refresh_dashboard.py --raw data/raw --out tableau/dashboard
```

Data: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) (Kaggle). Raw files are not stored in this repository.

---
*Independent project (2026) using the public Olist dataset.*
