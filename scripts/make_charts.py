"""Build the README charts in images/ from data/olist.duckdb."""
import sys
from pathlib import Path

import duckdb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.path.insert(0, "src")
import risk_model as R  # noqa: E402

BLUE, GREY, TEXT, TEXT2, RED = "#257de0", "#b0b0b0", "#191919", "#666666", "#d9534f"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": GREY, "axes.labelcolor": TEXT2,
                     "xtick.color": TEXT2, "ytick.color": TEXT2, "axes.spines.top": False,
                     "axes.spines.right": False, "figure.dpi": 150})
OUT = Path("images"); OUT.mkdir(exist_ok=True)
con = duckdb.connect("data/olist.duckdb", read_only=True)
sql = lambda f: con.sql(open(f"sql/{f}.sql").read()).df()  # noqa: E731


def title(ax, t, sub=None):
    ax.set_title(t, loc="left", fontsize=12, color=TEXT, fontweight="bold", pad=22 if sub else 8)
    if sub:
        ax.text(0, 1.02, sub, transform=ax.transAxes, color=TEXT2, fontsize=9)


def review_cliff():
    d = sql("02_review_by_lateness")
    d["label"] = d.delivery_timing.str[4:]
    fig, ax = plt.subplots(figsize=(8, 3.8))
    col = [GREY] * 3 + [RED] * 3
    ax.bar(d.label, d.avg_review, color=col, width=0.6)
    for x, (v, o) in enumerate(zip(d.avg_review, d.orders)):
        ax.text(x, v + 0.06, f"{v:.1f}", ha="center", color=TEXT, fontsize=10)
        ax.text(x, 0.15, f"{o:,}\norders", ha="center", color="white", fontsize=8)
    ax.set_ylim(0, 5); ax.set_ylabel("Average review (1-5)")
    ax.tick_params(axis="x", labelsize=9)
    title(ax, "Arriving early earns little; arriving late costs a lot",
          "Average review score by delivery time vs the promised date")
    fig.tight_layout(); fig.savefig(OUT / "review_cliff.png")


def same_distance():
    f = con.sql("SELECT customer_state, distance_km, is_late FROM fact_orders "
                "WHERE customer_state IN ('SP','RJ','MG') AND distance_km IS NOT NULL").df()
    bins = [0, 100, 300, 500, 800, 1500]
    labels = ["<100", "100-300", "300-500", "500-800", "800-1,500"]
    f["band"] = pd.cut(f.distance_km, bins, labels=labels)
    t = f.pivot_table(index="band", columns="customer_state", values="is_late", aggfunc="mean", observed=True) * 100
    fig, ax = plt.subplots(figsize=(8, 3.8))
    for st, c, lw in [("RJ", RED, 2.5), ("SP", BLUE, 2), ("MG", GREY, 2)]:
        ax.plot(t.index.astype(str), t[st], marker="o", color=c, lw=lw, ms=6)
        dy = {"RJ": 0, "SP": 0.45, "MG": -0.45}[st]
        ax.text(len(t) - 0.85, t[st].iloc[-1] + dy, {"RJ": "Rio de Janeiro", "SP": "São Paulo", "MG": "Minas Gerais"}[st],
                color=c if st != "MG" else TEXT2, va="center", fontsize=9)
    ax.set_xlim(-0.3, len(t) + 0.6)
    ax.set_ylabel("% of orders late"); ax.set_xlabel("Seller-to-customer distance (km)")
    ax.grid(axis="y", color="#eeeeee")
    title(ax, "Rio orders run late even over short distances",
          "Late-delivery rate by distance, three largest customer states")
    fig.tight_layout(); fig.savefig(OUT / "rio_same_distance.png")


def seller_concentration():
    d = con.sql("SELECT seller_id, SUM(seller_missed_handoff::INT) m FROM fact_orders GROUP BY 1 ORDER BY m DESC").df()
    x = np.arange(1, len(d) + 1) / len(d) * 100
    y = d.m.cumsum() / d.m.sum() * 100
    k = int((y < 50).sum()) + 1
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.plot(x, y, color=BLUE, lw=2.2)
    ax.plot([0, 100], [0, 100], color=GREY, lw=1, ls="--")
    ax.scatter([x[k - 1]], [y.iloc[k - 1]], color=BLUE, zorder=3)
    ax.annotate(f"{k} sellers ({x[k-1]:.1f}% of all)\ncause half of all late hand-offs",
                xy=(x[k - 1], y.iloc[k - 1]), xytext=(12, 35), fontsize=9, color=TEXT,
                arrowprops=dict(arrowstyle="-", color=TEXT2, lw=0.8))
    ax.set_xlabel("% of sellers, worst first"); ax.set_ylabel("% of late hand-offs")
    ax.set_xlim(0, 100); ax.set_ylim(0, 102)
    title(ax, "A few sellers cause most late hand-offs to the carrier",
          "Cumulative share of orders handed over after the shipping deadline")
    fig.tight_layout(); fig.savefig(OUT / "seller_concentration.png")
    return k


def monthly():
    d = sql("05_monthly_kpis")
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ax.plot(d.month, d.late_pct, color=BLUE, lw=2.2, marker="o", ms=4)
    for m, lab in [("2017-11-01", "Nov 2017\n(Black Friday)"), ("2018-03-01", "Feb-Mar 2018")]:
        r = d[d.month == m].iloc[0]
        ax.annotate(f"{lab}: {r.late_pct:.0f}%", xy=(r.month, r.late_pct), xytext=(0, 10),
                    textcoords="offset points", ha="center", fontsize=9, color=TEXT)
    ax.set_ylabel("% of orders late"); ax.set_ylim(0, 23)
    ax.grid(axis="y", color="#eeeeee")
    title(ax, "Lateness comes in waves, not a steady rate", "Late-delivery rate by purchase month")
    fig.tight_layout(); fig.savefig(OUT / "monthly_late_rate.png")


def risk_gains():
    f, train = R.load()
    res, scores = R.evaluate(f, train)
    y = f.late.values[~train]
    fig, ax = plt.subplots(figsize=(7, 3.8))
    curves = [("Risk score (logistic regression)", scores["Logistic regression"], BLUE),
              ("Rule: least time left before promise", -f.loc[~train, "slack_days"].values, GREY)]
    for lab, s, c in curves:
        order = np.argsort(-s)
        cum = np.cumsum(y[order]) / y.sum() * 100
        ax.plot(np.arange(1, len(y) + 1) / len(y) * 100, cum, color=c, lw=2.2, label=lab)
    ax.plot([0, 100], [0, 100], color=GREY, lw=1, ls="--", label="Random")
    ax.axvline(10, color=TEXT2, lw=0.8, ls=":")
    cap = res.set_index("model").loc["Logistic regression", "late_orders_caught_in_top_10pct"] * 100
    ax.text(12, 84, f"Flag the riskiest 10% of orders\n→ catch {cap:.0f}% of late ones", fontsize=9, color=TEXT)
    ax.set_xlabel("% of orders flagged, riskiest first"); ax.set_ylabel("% of late orders caught")
    ax.legend(frameon=False, loc="lower right", fontsize=9)
    title(ax, "Flagging risky parcels at hand-off", "Test set: orders bought Jan-Aug 2018 (model trained on 2017)")
    fig.tight_layout(); fig.savefig(OUT / "risk_gains.png")
    return res


if __name__ == "__main__":
    review_cliff(); same_distance(); print(seller_concentration()); monthly(); print(risk_gains())
