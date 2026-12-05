"""Late-delivery risk score, computed at the moment the seller hands the parcel to the carrier.

Everything used is known at that moment: days left before the promised date,
distance, destination state, how long the seller took, basket size, freight,
and the seller's past record (from the training period only).
Validated on a time split: train on orders bought before 2018, test on 2018.
"""
import duckdb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

DB = "data/olist.duckdb"
SPLIT = "2018-01-01"
NUM = ["slack_days", "distance_km", "seller_days", "n_items", "freight_value",
       "item_value", "seller_past_miss_rate", "seller_past_orders", "promised_days"]
CAT = ["customer_state", "seller_state", "purchase_month"]


def load():
    f = duckdb.connect(DB, read_only=True).sql("SELECT * FROM fact_orders").df()
    f = f[f.purchased_at >= "2017-01-01"].copy()          # 2016 has only a few hundred orders
    f["slack_days"] = (f.promised_date - f.handed_to_carrier_at).dt.total_seconds() / 86400
    f["purchase_month"] = f.purchased_at.dt.month.astype(str)
    f["distance_km"] = f.distance_km.fillna(f.distance_km.median())
    train = f.purchased_at < SPLIT
    hist = (f[train].groupby("seller_id")
              .agg(seller_past_miss_rate=("seller_missed_handoff", "mean"),
                   seller_past_orders=("order_id", "size")))
    f = f.join(hist, on="seller_id")
    f["seller_past_orders"] = f.seller_past_orders.fillna(0)
    f["seller_past_miss_rate"] = f.seller_past_miss_rate.fillna(hist.seller_past_miss_rate.mean())
    f["late"] = f.is_late.astype(int)
    return f, train


def models():
    pre = ColumnTransformer([("num", StandardScaler(), NUM),
                             ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=50), CAT)])
    return {
        "Logistic regression": make_pipeline(pre, LogisticRegression(max_iter=2000, C=0.5)),
        "Gradient boosting": make_pipeline(
            ColumnTransformer([("num", "passthrough", NUM),
                               ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=50,
                                                     sparse_output=False), CAT)]),
            HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=31,
                                           random_state=0)),
    }


def capture_at(y, score, share):
    """Share of all late orders found in the top `share` of orders by risk score."""
    k = int(len(score) * share)
    top = np.argsort(-score)[:k]
    return y[top].sum() / y.sum(), y[top].mean()


def evaluate(f, train):
    X, y = f[NUM + CAT], f.late.values
    rows, scores = [], {}
    for name, m in models().items():
        m.fit(X[train], y[train])
        s = m.predict_proba(X[~train])[:, 1]
        scores[name] = s
        cap, prec = capture_at(y[~train], s, 0.10)
        rows.append({"model": name, "test_auc": roc_auc_score(y[~train], s),
                     "late_orders_caught_in_top_10pct": cap, "precision_top_10pct": prec})
    # simple rule for comparison: fewest days of slack first
    s = -f.loc[~train, "slack_days"].values
    cap, prec = capture_at(y[~train], s, 0.10)
    rows.append({"model": "Rule: least slack left", "test_auc": roc_auc_score(y[~train], s),
                 "late_orders_caught_in_top_10pct": cap, "precision_top_10pct": prec})
    return pd.DataFrame(rows), scores


if __name__ == "__main__":
    f, train = load()
    print("train", train.sum(), "test", (~train).sum(), "late rate test", f.late[~train].mean().round(3))
    print(evaluate(f, train)[0].round(3).to_string())
