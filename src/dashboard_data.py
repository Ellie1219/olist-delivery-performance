"""Data for the Tableau delivery monitor.

The dashboard works from one order-level table, so every chart and headline number is
calculated in Tableau for whatever months and region the viewer selects. When new orders
arrive, rerun this script (or src/refresh_dashboard.py) and republish.

Usage: python src/dashboard_data.py <output_dir>
Reads data/olist.duckdb (sql/01_build_model.sql). Writes:
  orders.csv   one row per delivered order (no customer or order ids)
  stages.csv   days spent with the seller and with the carrier, long format for a stacked bar
  levers.csv   estimated effect of three improvement actions (re-estimated on each run; a check on the README figures, not used by the workbook)
  kpis.json    labels such as the data period
"""
import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import risk_model  # noqa: E402

DB = "data/olist.duckdb"
START = "2017-01-01"        # 2016 has only a few hundred orders
MIN_MONTH_ORDERS = 500      # leave out thin months at the edges of the data
EDGE_DAYS = 20              # days early/late beyond this are grouped at the ends
BANDS = [0, 100, 300, 500, 800, 1500]
STATES = {"AC": "Acre", "AL": "Alagoas", "AM": "Amazonas", "AP": "Amapá", "BA": "Bahia", "CE": "Ceará",
          "DF": "Distrito Federal", "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MG": "Minas Gerais",
          "MS": "Mato Grosso do Sul", "MT": "Mato Grosso", "PA": "Pará", "PB": "Paraíba", "PE": "Pernambuco",
          "PI": "Piauí", "PR": "Paraná", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte", "RO": "Rondônia",
          "RR": "Roraima", "RS": "Rio Grande do Sul", "SC": "Santa Catarina", "SE": "Sergipe", "SP": "São Paulo",
          "TO": "Tocantins"}
REGIONS = {"Southeast": ["SP", "RJ", "MG", "ES"], "South": ["PR", "SC", "RS"],
           "Central-West": ["DF", "GO", "MT", "MS"], "Northeast": ["BA", "SE", "AL", "PE", "PB", "RN", "CE", "PI", "MA"],
           "North": ["AM", "PA", "AC", "RO", "RR", "AP", "TO"]}
REGION_OF = {s: r for r, ss in REGIONS.items() for s in ss}
RISK_SHARES = [0.05, 0.10, 0.15, 0.20, 0.25, 0.30]


def month_label(ts):
    return pd.Timestamp(ts).strftime("%b %Y")


def build(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    f = duckdb.connect(DB, read_only=True).sql("SELECT * FROM fact_orders").df()
    f["month"] = f.purchased_at.dt.to_period("M").dt.to_timestamp()
    counts = f.groupby("month").size()
    keep = counts[(counts >= MIN_MONTH_ORDERS) & (counts.index >= START)].index
    f = f[f.month.between(keep.min(), keep.max())].copy()
    f["late"] = f.is_late.astype(int)
    f["missed"] = f.seller_missed_handoff.astype(int)

    # ---- orders.csv: one row per order ----
    band = pd.cut(f.distance_km, BANDS, labels=[f"{a}–{b} km" for a, b in zip(BANDS[:-1], BANDS[1:])])
    o = pd.DataFrame({
        "month": f.month.dt.strftime("%Y-%m-%d"),
        "months_back": (f.month.dt.year - f.month.max().year) * -12 - (f.month.dt.month - f.month.max().month),
        "state_code": f.customer_state,
        "state": f.customer_state.map(lambda c: f"{STATES.get(c, c)} ({c})"),
        "state_name": f.customer_state.map(STATES),
        "region": f.customer_state.map(REGION_OF),
        "seller": "Seller " + f.seller_id.str[:6],
        "orders": 1, "late": f.late, "missed": f.missed,
        "handoff": np.where(f.missed == 1, "Missed shipping deadline", "Met shipping deadline"),
        "review": f.review_score,
        "reviewed": f.review_score.notna().astype(int),
        "one_star": (f.review_score == 1).astype(int),
        "days_vs_promise": f.days_late.clip(-EDGE_DAYS, EDGE_DAYS),
        "timing": np.select([f.days_late > 0, f.days_late == 0], ["Late", "On the promised day"], "Early"),
        "promised_days": f.promised_days, "delivery_days": f.total_days.round(1),
        "band": band.astype(object).fillna(""),
        "band_order": band.cat.codes,
    })
    o["late_cause"] = np.where(o.late == 1, np.where(o.missed == 1, "Seller handed over late", "Handed over on time, late in transit"), "")
    dl = f.days_late.values
    o["delay_bucket"] = np.select([dl <= -8, dl <= -1, dl <= 0, dl <= 3, dl <= 7],
                                  ["8+ days early", "1–7 days early", "On the day", "1–3 days late", "4–7 days late"], "8+ days late")
    o["delay_order"] = np.select([dl <= -8, dl <= -1, dl <= 0, dl <= 3, dl <= 7], [1, 2, 3, 4, 5], 6)
    o["stars"] = np.where(f.review_score.notna(), f.review_score.fillna(0).astype(int).astype(str) + " star", "")
    o["stars"] = o["stars"].str.replace("^([2-5]) star$", r"\1 stars", regex=True)
    o["gauge_seg"] = pd.Series(np.arange(len(o)) % 11 + 1).map("{:02d}".format).values   # eleven slices used to draw the half-circle gauge
    o.to_csv(out / "orders.csv", index=False)

    # ---- stages.csv: seller vs carrier days, long format ----
    base = pd.DataFrame({"month": o.month.values, "months_back": o.months_back.values, "state": o.state.values, "region": o.region.values,
                         "outcome": np.where(f.late == 1, "Late orders", "On-time orders")})
    st = pd.concat([base.assign(stage="Seller: purchase to hand-off", days=f.seller_days.values),
                    base.assign(stage="Carrier: hand-off to customer", days=f.carrier_days.values)])
    st = st.groupby(["month", "months_back", "state", "region", "outcome", "stage"]).agg(orders=("days", "size"), days=("days", "sum")).reset_index()
    st.round(1).to_csv(out / "stages.csv", index=False)

    # ---- levers.csv: estimated effect of three actions, on all months in the data ----
    n_late = int(f.late.sum())
    s = f.groupby("seller_id").missed.sum().sort_values(ascending=False)
    n_watch = int((s.cumsum() / s.sum() < 0.5).sum() + 1)
    base_rate = f[f.missed == 0].late.mean()
    x = f[f.seller_id.isin(s.index[:n_watch]) & (f.missed == 1)]
    seller_avoid = x.late.sum() - len(x) * base_rate
    g = f[f.customer_state.isin(["SP", "RJ"]) & f.distance_km.notna()].copy()
    g["band"] = pd.cut(g.distance_km, BANDS)
    sp = g[g.customer_state == "SP"].groupby("band", observed=True).late.mean()
    rj = g[g.customer_state == "RJ"].copy()
    rj["sp_rate"] = rj.band.map(sp).astype(float)
    rio_avoid = rj.late.sum() - rj.sp_rate.sum(skipna=True)
    fm, train = risk_model.load()
    _, scores = risk_model.evaluate(fm, train)
    y = fm.late.values[~train.values]
    rows = [dict(action=f"Get {n_watch} sellers to ship on time", lever="sellers", order=1,
                 flag_share=0, late_orders=seller_avoid, share=seller_avoid / n_late, kind="Late orders avoided"),
            dict(action="Speed up Rio's last mile", lever="rio", order=2,
                 flag_share=0, late_orders=rio_avoid, share=rio_avoid / n_late, kind="Late orders avoided")]
    for sh in RISK_SHARES:
        cap, _ = risk_model.capture_at(y, scores["Logistic regression"], sh)
        rows.append(dict(action="Warn customers of risky parcels", lever="risk", order=3,
                         flag_share=sh, late_orders=cap * n_late, share=cap, kind="Late orders warned in advance"))
    pd.DataFrame(rows).round(4).to_csv(out / "levers.csv", index=False)

    k = {"period": f"{month_label(f.month.min())} – {month_label(f.month.max())}",
         "first_month": month_label(f.month.min()), "latest_month": month_label(f.month.max()),
         "months": int(f.month.nunique()), "orders": int(len(f)), "watch_sellers": n_watch,
         "model_test_start": month_label(risk_model.SPLIT)}
    (out / "kpis.json").write_text(json.dumps(k, indent=1, ensure_ascii=False))
    print(json.dumps(k, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "tableau/dashboard"))
