"""Build the Tableau Public delivery monitor (olist_delivery_dashboard.twb / .twbx) and its extracts.

Usage: python dashboard/build_olist.py <data_dir> [<data_dir as Tableau sees it>]
<data_dir> holds orders.csv, stages.csv and kpis.json from src/dashboard_data.py.

The workbook is a monitoring tool: every number is calculated in Tableau from order-level
data for the months and region the viewer picks, so nothing on it is typed in by hand.
Publish the packaged .twbx.
"""
import json
import pandas as pd
import os
import sys
import zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import twb  # noqa: E402
from twb import DS, Sheet, Param, RangeParam, workbook_multi, dim, agg, month  # noqa: E402

OUT_DIR = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "tableau/dashboard")
D = sys.argv[2] if len(sys.argv) > 2 else OUT_DIR
K = json.load(open(os.path.join(OUT_DIR, "kpis.json")))
NAME = "olist_delivery_dashboard"

# Olist-style theme: marketplace blue on a white header, indigo text, teal as the second colour
BLUE, NAVY, GREY, TEAL, MID, ORANGE = "#2f45e6", "#17154d", "#c3c5d6", "#12b5a6", "#8f93b3", "#e8590c"
MUTED = "#6b6e8f"
twb.THEME.update(page="#f4f4fa", card="#ffffff", card_border="#e2e3ef",
                 header_bg="#ffffff", header_title=NAVY, header_sub="#5b5f86", accent_strip=BLUE,
                 number=BLUE, caption="#33355a", text=NAVY, muted=MUTED)
F1, F0, P1, P0 = "n#,##0.0", "n#,##0", "p0.0%", "p0%"
S = lambda n, c=None: (n, "string", "dimension", c)
R = lambda n, c=None, f=F1: (n, "real", "measure", c, f)
I = lambda n, c=None: (n, "integer", "measure", c, F0)
MONTH = ("month", "date", "dimension", "Month")
REGIONS = ["All regions", "Southeast", "South", "Northeast", "Central-West", "North"]

# ---- viewer controls ----
PM = RangeParam("months", "Parameter 1", "Months shown (latest)", 12, 3, K["months"], 1, "n0")
PR = Param("region", "Parameter 2", "Customer region", REGIONS, "All regions")
PT = RangeParam("target", "Parameter 3", "Late-rate target", 0.07, 0.02, 0.15, 0.005, P1)
PS = RangeParam("sellers", "Parameter 4", "Late hand-offs fixed", 1.0, 0, 1, 0.05, P0)
PRio = RangeParam("rio", "Parameter 5", "Rio gap closed", 1.0, 0, 1, 0.05, P0)
PF = RangeParam("flag", "Parameter 6", "Parcels flagged", 0.10, 0.05, 0.30, 0.05, P0)
PX = RangeParam("missx", "Parameter 7", "Act-first limit: handed over late", 0.20, 0.05, 0.50, 0.01, P0)
PY = RangeParam("latey", "Parameter 8", "Act-first limit: delivered late", 0.10, 0.02, 0.30, 0.01, P0)
WINDOW = "[months_back] < [Parameters].[Parameter 1]"   # months_back: 0 = latest month in the data
REGION = "([Parameters].[Parameter 2] = 'All regions' OR [region] = [Parameters].[Parameter 2])"


def flag_calc(ds, name, caption, formula, params):
    """Boolean calc used as a 'keep true' filter (see Sheet.param_filters)."""
    ds.calc(name, caption, formula, "boolean")
    ds.param_refs = getattr(ds, "param_refs", {})
    ds.param_refs[name] = params
    return name


# ---- data sources ----
od = DS("ord20", D, "orders.csv", [MONTH, I("months_back"), S("state_code", "State code"), S("state", "State"), S("state_name", "State"), S("region", "Region"),
     S("seller", "Seller"), I("orders", "Orders"), I("late", "Late orders"), I("missed", "Missed hand-offs"), S("handoff", "Seller hand-off"),
     R("review", "Review"), I("reviewed"), I("one_star"), ("days_vs_promise", "integer", "dimension", "Days vs promised date"),
     S("timing", "Delivery timing"), R("promised_days"), R("delivery_days"), S("band", "Seller-to-customer distance"), I("band_order"),
     S("late_cause", "Cause of delay"), S("delay_bucket", "Delivery vs promised date"), I("delay_order"), S("stars", "Review"), S("gauge_seg")])
od.semantic, od.country = {"state_name": "[State].[Name]"}, "Brazil"
od.calc("late_rate", "Late rate", "SUM([late]) / SUM([orders])", fmt=P1)
od.calc("avg_review", "Average review (stars)", "SUM([review]) / SUM([reviewed])", fmt="n0.00")
od.calc("one_star_rate", "Share of 1-star reviews", "SUM([one_star]) / SUM([reviewed])", fmt=P0)
od.calc("buffer", "Days delivered ahead of the promise", "(SUM([promised_days]) - SUM([delivery_days])) / SUM([orders])", fmt=F1)
od.calc("miss_rate", "Share of orders handed over late", "SUM([missed]) / SUM([orders])", fmt=P0)
od.calc("months_above", "Months above target",
        "COUNTD(IIF({INCLUDE [month] : SUM([late]) / SUM([orders])} > [Parameters].[Parameter 3], [month], NULL))", "integer", F0)
od.calc("priority", "Seller group",
        "IIF(SUM([missed]) / SUM([orders]) > [Parameters].[Parameter 7] AND SUM([late]) / SUM([orders]) > [Parameters].[Parameter 8], 'Act first', 'Keep watching')",
        "string")
od.calc("callout", "Seller to act on first",
        "IIF(SUM([missed]) / SUM([orders]) > [Parameters].[Parameter 7] AND SUM([late]) / SUM([orders]) > [Parameters].[Parameter 8], REPLACE(ATTR([seller]), 'Seller ', ''), '')",
        "string")
# ---- latest month against the month before (months_back 0 and 1), shown under the headline numbers ----
LATEST = K["latest_month"]
PREV = pd.Timestamp(LATEST).replace(day=1) - pd.offsets.MonthBegin(1)
PREV_M = PREV.strftime("%b")
_TOTAL = False   # True while building a calc for a sheet split into several marks (the gauge): sum over all of them
def _m(field, back):
    x = f"SUM(IIF([months_back] = {back}, [{field}], 0))"
    return f"TOTAL({x})" if _TOTAL else x
def _ratio(num, den, back):
    return f"({_m(num, back)} / {_m(den, back)})"
def latest_line(name, num, den, unit):
    """String calc: '<latest month>: <value> (▲ <change> vs <previous month>)'. unit: pct (points), stars, count (% change)."""
    if unit == "count":
        cur, prev = _m(num, 0), _m(num, 1)
        val = f"STR({cur})"
        chg = f"STR(ROUND(ABS({cur} / {prev} - 1) * 100, 0)) + '%'"
    elif unit == "pct":
        cur, prev = _ratio(num, den, 0), _ratio(num, den, 1)
        val = f"STR(ROUND({cur} * 100, 1)) + '%'"
        chg = f"STR(ROUND(ABS({cur} - {prev}) * 100, 1)) + ' pts'"
    else:
        cur, prev = _ratio(num, den, 0), _ratio(num, den, 1)
        val = f"STR(ROUND({cur}, 2))"
        chg = f"STR(ROUND(ABS({cur} - {prev}), 2))"
    od.calc(name, f"{LATEST} vs {PREV_M}",
            f"IIF({_m(den, 0)} = 0 OR {_m(den, 1)} = 0, '{LATEST}: no orders in this view', "
            f"'{LATEST}: ' + {val} + '  (' + IIF({cur} >= {prev}, '▲ ', '▼ ') + {chg} + ' vs {PREV_M})')", "string")
    od.agg_strings = getattr(od, "agg_strings", set()) | {name}
    return ("usr:" + name + ":nk", name, "User", "nominal")
CHG_LATE = latest_line("chg_late", "late", "orders", "pct")
CHG_MISS = latest_line("chg_miss", "missed", "orders", "pct")
CHG_REVIEW = latest_line("chg_review", "review", "reviewed", "stars")
CHG_COUNT = latest_line("chg_count", "late", "orders", "count")
_TOTAL = True
CHG_GAUGE = latest_line("chg_gauge", "late", "orders", "pct")
_TOTAL = False

GMAX = 0.20   # gauge scale: 0% to 20% late
RATE_T = "(TOTAL(SUM([late])) / TOTAL(SUM([orders])))"
ANG = f"(MIN({RATE_T}, {GMAX}) / {GMAX} * 180)"
od.calc("late_rate_all", "Late rate, selected months", RATE_T, fmt=P1)
od.calc("gauge_y", "Gauge position", "MIN(0.0)", fmt=F1)   # puts the pie centre on the bottom edge so only the top half shows
# Gauge in degrees: 0 = left end (0% late), 180 = right end (GMAX). The arc is filled from 0 to the late rate
# (green within target, orange above), the rest is a light grey track, and a 2-degree navy tick marks the target.
# Five pieces in dial order (X1..X5), each split at the top of the dial because Tableau draws pie slices clockwise
# from 12 o'clock: right half first, then the hidden lower half, then the left half.
def _deg(x):
    return f"(MIN({x}, {GMAX}) / {GMAX} * 180)"
_V, _T = _deg(RATE_T), _deg("[Parameters].[Parameter 3]")
_A, _B = f"MAX({_T} - 1, 0)", f"MIN({_T} + 1, 180)"
_P = ["0", f"MIN({_V}, {_A})", _A, _B, f"MAX({_V}, {_B})", "180"]
_cases = []
for i in range(1, 6):
    _cases.append(f"WHEN '{i:02d}' THEN MAX({_P[i]}, 90) - MAX({_P[i-1]}, 90)")
    _cases.append(f"WHEN '{i + 6:02d}' THEN MIN({_P[i]}, 90) - MIN({_P[i-1]}, 90)")
od.calc("gauge_size", "Gauge slice", "CASE ATTR([gauge_seg]) " + " ".join(_cases) + " ELSE 180 END", fmt=F0)
_FILL = f"IIF({RATE_T} > [Parameters].[Parameter 3], 'Late rate, above target', 'Late rate, within target')"
od.calc("gauge_colour", "Gauge",
        "CASE ATTR([gauge_seg]) WHEN '06' THEN 'Hidden' WHEN '03' THEN 'Target' WHEN '09' THEN 'Target' "
        "WHEN '02' THEN 'Track' WHEN '05' THEN 'Track' WHEN '08' THEN 'Track' WHEN '11' THEN 'Track' "
        f"ELSE {_FILL} END", "string")
od.calc("cause_rate", "Share of the month's orders", "SUM([late]) / MIN({EXCLUDE [late_cause] : SUM([orders])})", fmt=P1)
od.calc("star_share", "Share of reviews", "SUM([reviewed]) / TOTAL(SUM([reviewed]))", fmt=P0)
od.calc("one_star_label", "1-star share", "IIF(ATTR([stars]) = '1 star', STR(ROUND(100 * SUM([reviewed]) / TOTAL(SUM([reviewed])), 0)) + '%', '')", "string")
od.agg_strings = od.agg_strings | {"priority", "callout", "gauge_colour", "one_star_label"}
GCOL = ("usr:gauge_colour:nk", "gauge_colour", "User", "nominal")
od.calc("gauge_label", "Gauge label",
        "IIF((ATTR([gauge_seg]) = '03' OR ATTR([gauge_seg]) = '09') AND [gauge_size] > 0, 'Target', '')", "string")
od.agg_strings = od.agg_strings | {"gauge_label"}
od.palette(GCOL, {"Late rate, within target": TEAL, "Late rate, above target": ORANGE, "Track": "#e6e7f0", "Target": NAVY, "Hidden": "#ffffff"})
V = flag_calc(od, "in_view", "In selected months and region", WINDOW + " AND " + REGION, [PM, PR])
W = flag_calc(od, "in_window", "In selected months", WINDOW, [PM])
CMP = flag_calc(od, "is_compare", "Rio, São Paulo or Minas Gerais", "([state_code] = 'RJ' OR [state_code] = 'SP' OR [state_code] = 'MG') AND [band_order] >= 0", [])
PRIO = ("usr:priority:nk", "priority", "User", "nominal")
CALLOUT = ("usr:callout:nk", "callout", "User", "nominal")
od.palette(dim("late_cause"), {"": "#ffffff", "Seller handed over late": BLUE, "Handed over on time, late in transit": TEAL})
od.palette(dim("timing"), {"Late": BLUE, "On the promised day": GREY, "Early": GREY})
od.palette(dim("state_code"), {"RJ": BLUE, "SP": TEAL, "MG": MID})
od.palette(dim("handoff"), {"Missed shipping deadline": BLUE, "Met shipping deadline": GREY})
od.palette(PRIO, {"Act first": BLUE, "Keep watching": GREY})
od.palette(dim("stars"), {"1 star": BLUE, "2 stars": MID, "3 stars": GREY, "4 stars": "#dcdde8", "5 stars": "#ecedf4"})

sg = DS("stg20", D, "stages.csv", [MONTH, I("months_back"), S("state", "State"), S("region", "Region"), S("outcome", "Orders"), S("stage", "Stage"),
     I("orders"), R("days")])
sg.calc("avg_stage_days", "Average days", "SUM([days]) / SUM([orders])", fmt=F1)
sg.palette(dim("stage"), {"Seller: purchase to hand-off": TEAL, "Carrier: hand-off to customer": BLUE})
VS = flag_calc(sg, "in_view", "In selected months and region", WINDOW + " AND " + REGION, [PM, PR])


# ---- helpers ----
T = dict(hide_axis_title=True)
NL = "\n"
def title(main, note=None):
    t = [(main, 11, NAVY, True)]
    if note is not None:
        t.append(note if isinstance(note, list) else (note, 9, MUTED, False))
    return t
def c(text, colour):             # coloured words inside a note line, used instead of a legend
    return (text, 9, colour, True)
def g(text):
    return (text, 9, MUTED, False)
def card(section, label):
    return [(section, 10, TEAL, True), (label, 11, NAVY, True)]
def kpi(name, measure, caption, ds=od, filt=None, params=(), change=None):
    return Sheet(name, ds, rows=[], cols=[], mark="Text", label=measure, big_label=(20, BLUE), param_filters=[filt or V],
                 uses_params=list(params), title=[(caption, 12, "#33355a", True)],
                 tooltip=[change] if change else (), after=[(f"<[{ds.name}].[{change[0]}]>", 10, MUTED, False)] if change else None)

lr = agg("usr", "late_rate")
sheets = [
    # Overview
    Sheet("Overview: gauge", od, rows=[agg("usr", "gauge_y")], cols=[], mark="Pie", axis_range=(0, 1), hide_axes=True, hide_axis_title=True, color=GCOL, wedge=agg("usr", "gauge_size"), detail=[dim("gauge_seg")],
          param_filters=[V], uses_params=[PT], mark_size=2.0, tooltip=[agg("usr", "late_rate_all"), CHG_GAUGE],
          label=("usr:gauge_label:nk", "gauge_label", "User", "nominal"),
          tooltip_text=["Late rate ", agg("usr", "late_rate_all"), " against a target of ", "<[Parameters].[Parameter 3]>"],
          title=[("Late rate in the selected months", 11, NAVY, True),
                 [(f"<[{od.name}].[usr:late_rate_all:qk]>", 20, BLUE, True), (" target ", 10, MUTED, False),
                  ("<[Parameters].[Parameter 3]>", 10, MUTED, True)],
                 (f"<[{od.name}].[usr:chg_gauge:nk]>", 9, MUTED, False)]),
    Sheet("Overview: monthly", od, rows=[lr], cols=[month("month")], mark="Line", mark_color=BLUE, markers=True, param_filters=[V],
          ref_lines=[(lr, PT)], ref_label="Target", tooltip=[agg("sum", "orders")],
          tooltip_text=[month("month"), NL, "Late rate: ", lr, NL, "Orders: ", agg("sum", "orders")],
          title=title("Late rate by month", "Share of orders delivered after the promised date. Click a state in the Routes card to filter"), **T),
    Sheet("Overview: causes", od, rows=[agg("usr", "cause_rate")], cols=[month("month")], mark="Bar", color=dim("late_cause"),
          param_filters=[V], tooltip=[agg("sum", "late")],
          tooltip_text=[month("month"), " · ", dim("late_cause"), NL, agg("usr", "cause_rate"), " of the month's orders (", agg("sum", "late"), " orders)"],
          title=title("Late rate each month, by cause",
                      [c("Seller", BLUE), g(" handed the parcel to the carrier after the deadline, or "), c("in transit", TEAL),
                       g(": handed over on time but still delivered late. Bars add up to the month's late rate")]), **T),
    Sheet("Overview: customer card", od, rows=[agg("usr", "avg_review")], cols=[dim("timing")], mark="Bar", color=dim("timing"),
          label=agg("usr", "avg_review"), sort=(dim("timing"), agg("sum", "days_vs_promise"), "ASC"), axis_range=(0, 5), hide_axes=True,
          param_filters=[V], title=card("CUSTOMER IMPACT", "Average review by delivery timing")),
    Sheet("Overview: routes card", od, rows=[dim("state_code")], cols=[lr], mark="Bar", mark_color=BLUE, label=lr,
          topn=(dim("state_code"), 8, "SUM([late])"), sort=(dim("state_code"), lr, "DESC"), hide_axes=True, param_filters=[V],
          title=card("ROUTES", "Late rate in the 8 states with the most late orders. Click a state")),
    Sheet("Overview: sellers card", od, rows=[dim("seller")], cols=[agg("usr", "miss_rate")], mark="Bar", mark_color=BLUE, label=agg("usr", "miss_rate"),
          topn=(dim("seller"), 8, "IIF(SUM([orders]) >= 30, SUM([missed]) / SUM([orders]), 0)"), sort=(dim("seller"), agg("usr", "miss_rate"), "DESC"), hide_axes=True, param_filters=[V],
          title=card("SELLERS", "Share of orders handed over late (sellers with 30+ orders)")),
    # Customer impact
    kpi("KPI: review", agg("usr", "avg_review"), "Average review (stars)", change=CHG_REVIEW),
    kpi("KPI: buffer", agg("usr", "buffer"), "Days delivered ahead of the promise"),
    Sheet("Customer: review curve", od, rows=[agg("usr", "avg_review")], cols=[dim("days_vs_promise")], mark="Line", mark_color=BLUE,
          markers=True, mark_size=0.6, axis_range=(1, 5), param_filters=[V],
          tooltip_text=[dim("days_vs_promise"), " days vs the promised date", NL, "Average review: ", agg("usr", "avg_review"), " stars"],
          title=title("Average star rating by delivery day",
                      "Left of 0 = arrived early, right of 0 = arrived late (in days). Values beyond 20 days are grouped at the ends"),
          hide_axis_title=False),
    Sheet("Customer: one star", od, rows=[dim("delay_bucket")], cols=[agg("usr", "star_share")], mark="Bar", color=dim("stars"),
          label=("usr:one_star_label:nk", "one_star_label", "User", "nominal"), param_filters=[V],
          filters=[(dim("stars"), ["1 star", "2 stars", "3 stars", "4 stars", "5 stars"])],
          sort=(dim("delay_bucket"), agg("min", "delay_order"), "ASC"), hide_axes=True, row_header_width=120,
          tooltip_text=[dim("delay_bucket"), NL, agg("usr", "star_share"), " of reviews gave ", dim("stars")],
          title=title("Mix of star ratings, from early to late deliveries",
                      [g("Each bar adds to 100% of reviews. "), c("1 star", BLUE), g(" share is labelled; "), c("2 stars", MID),
                       g(", 3 to 5 stars in light grey")]), **T),
    Sheet("Customer: map", od, rows=[], cols=[], mark="Multipolygon", color=agg("usr", "buffer"), detail=[dim("state_name"), dim("state")],
          label=dim("state_code"), tooltip=[agg("usr", "avg_review"), lr], param_filters=[V],
          tooltip_text=[dim("state"), NL, agg("usr", "buffer"), " days ahead of the promise on average", NL,
                        "Late rate ", lr, " · average review ", agg("usr", "avg_review")],
          title=title("Days delivered ahead of the promised date, by customer state",
                      "Average days of buffer before the promise; darker = more days; scale at bottom right. Click a state to filter the left charts"), **T),
    # Routes & carriers
    kpi("KPI: late orders", agg("sum", "late"), "Late orders", change=CHG_COUNT),
    kpi("KPI: carrier days", agg("usr", "avg_stage_days"), "Average days with the carrier, late orders", ds=sg, filt=VS),
    Sheet("Routes: same distance", od, rows=[lr], cols=[dim("band")], mark="Line", color=dim("state_code"), markers=True,
          param_filters=[W, CMP], tooltip=[agg("sum", "orders")],
          tooltip_text=[dim("state_code"), " · ", dim("band"), NL, "Late rate: ", lr, NL, agg("sum", "orders"), " orders"],
          title=title("Late rate at the same seller-to-customer distance",
                      [c("Rio de Janeiro", BLUE), g(", "), c("Minas Gerais", MID), g(", "), c("São Paulo", TEAL),
                       g(". Equal distance rules out a longer trip as the reason. Not affected by the region filter")]), **T),
    Sheet("Routes: stages", sg, rows=[dim("outcome")], cols=[agg("usr", "avg_stage_days")], mark="Bar", color=dim("stage"),
          label=agg("usr", "avg_stage_days"), param_filters=[VS],
          tooltip_text=[dim("outcome"), " · ", dim("stage"), NL, agg("usr", "avg_stage_days"), " days on average"],
          title=title("Average days from purchase to delivery",
                      [c("Seller", TEAL), g(": purchase to hand-off, then "), c("carrier", BLUE), g(": hand-off to customer. Labels in days")])),
    Sheet("Routes: states", od, rows=[], cols=[], mark="Multipolygon", color=lr, detail=[dim("state_name"), dim("state")],
          label=dim("state_code"), tooltip=[agg("sum", "late"), agg("sum", "orders")], param_filters=[V],
          tooltip_text=[dim("state"), NL, "Late rate: ", lr, NL, agg("sum", "late"), " late of ", agg("sum", "orders"), " orders"],
          title=title("Late rate by customer state", "Darker = higher late rate; scale at bottom right. Click a state to filter the stage chart"), **T),
    # Sellers
    kpi("KPI: miss rate", agg("usr", "miss_rate"), "Orders handed to the carrier after the deadline", change=CHG_MISS),
    kpi("KPI: seller late rate", lr, "Late rate", change=CHG_LATE),
    Sheet("Sellers: priority", od, rows=[lr], cols=[agg("usr", "miss_rate")], mark="Circle", color=PRIO,
          detail=[dim("seller")], label=CALLOUT, topn=(dim("seller"), 20, "SUM([missed])"), param_filters=[V],
          ref_lines=[(agg("usr", "miss_rate"), PX), (lr, PY)], tooltip=[agg("sum", "orders"), agg("sum", "missed")],
          tooltip_text=[dim("seller"), NL, agg("sum", "orders"), " orders, ", agg("sum", "missed"), " handed over late (", agg("usr", "miss_rate"), ")", NL,
                        "Late rate ", lr],
          title=title("The 20 sellers with the most missed deadlines",
                      [g("Across: share of their orders handed over late. Up: share delivered late. "), c("Act first", BLUE),
                       g(" = past both dashed lines (over 20% handed over late and over 10% delivered late). Click a seller")]),
          hide_axis_title=False),
    Sheet("Sellers: ranking", od, rows=[dim("seller")], cols=[agg("usr", "miss_rate")], mark="Bar", color=PRIO,
          label=agg("usr", "miss_rate"), topn=(dim("seller"), 12, "IIF(SUM([orders]) >= 30, SUM([missed]) / SUM([orders]), 0)"),
          sort=(dim("seller"), agg("usr", "miss_rate"), "DESC"), hide_axes=True, param_filters=[V], uses_params=[PX, PY],
          tooltip=[agg("sum", "orders"), agg("sum", "missed"), lr, agg("usr", "avg_review")],
          tooltip_text=[dim("seller"), NL, agg("sum", "missed"), " of ", agg("sum", "orders"), " orders handed to the carrier late (", agg("usr", "miss_rate"), ")",
                        NL, "Late rate ", lr, " · average review ", agg("usr", "avg_review"), " stars"],
          title=title("Sellers handing over the largest share of orders late",
                      [g("Share of each seller's own orders handed over after the deadline; only sellers with 30+ orders in the selected months. "),
                       c("Blue", BLUE), g(" = also late for customers (Act first). Hover for counts and average review")]), **T),
    Sheet("Sellers: deadline", od, rows=[lr], cols=[dim("handoff")], mark="Bar", color=dim("handoff"), label=lr, param_filters=[V],
          tooltip=[agg("sum", "orders")], hide_axes=True,
          tooltip_text=[dim("handoff"), NL, "Late rate: ", lr, NL, agg("sum", "orders"), " orders"],
          title=title("Late rate when the seller missed or met the shipping deadline", "Click a seller in either chart above to see theirs"), **T),
]
# the carrier-days KPI looks only at late orders, carrier stage
sheets[[s.name for s in sheets].index("KPI: carrier days")].filters = [(dim("outcome"), ["Late orders"]), (dim("stage"), ["Carrier: hand-off to customer"])]

HB = 11500           # header band
FB, FH = HB, 13500   # control and KPI row
B0 = FB + FH
CW = 17000           # width of one control


def top_row(params, kpis):
    z = [("param", p, i * CW, FB, CW, FH) for i, p in enumerate(params)]
    x0 = len(params) * CW
    w = (100000 - x0) // len(kpis)
    for i, k_ in enumerate(kpis):
        z.append(("sheet", k_, x0 + i * w, FB, w if i < len(kpis) - 1 else 100000 - x0 - i * w, FH))
    return z


dashboards = [
    dict(name="Overview", header_h=HB, title="Olist delivery monitor",
         subtitle=f"Delivered orders {K['period']} · data to {K['latest_month']}, refreshed monthly. Pick the months and region; every page follows the same choice",
         zones=[("param", PM, 0, FB, 33000, FH), ("param", PR, 33000, FB, 33000, FH), ("param", PT, 66000, FB, 34000, FH),
                ("sheet", "Overview: gauge", 0, B0, 20000, 37000),
                ("sheet", "Overview: monthly", 20000, B0, 36000, 37000),
                ("sheet", "Overview: causes", 56000, B0, 44000, 37000),
                ("sheet", "Overview: customer card", 0, B0 + 37000, 30000, 100000 - B0 - 37000),
                ("sheet", "Overview: routes card", 30000, B0 + 37000, 36000, 100000 - B0 - 37000),
                ("sheet", "Overview: sellers card", 66000, B0 + 37000, 34000, 100000 - B0 - 37000)]),
    dict(name="Customer impact", header_h=HB, title="Customer impact",
         subtitle="How do delivery times affect reviews, and how much buffer does each state's promise leave?",
         zones=top_row([PM, PR], ["KPI: review", "KPI: buffer"]) + [
                ("sheet", "Customer: review curve", 0, B0, 55000, 39000),
                ("sheet", "Customer: one star", 0, B0 + 39000, 55000, 100000 - B0 - 39000),
                ("sheet", "Customer: map", 55000, B0, 45000, 100000 - B0),
                ("legend", "Customer: map", "[federated.ord20].[usr:buffer:qk]", 83000, 100000 - 9000, 16000, 7000)]),
    dict(name="Routes & carriers", header_h=HB, title="Routes & carriers",
         subtitle="Where do late orders go, and does the delay happen with the seller or with the carrier?",
         zones=top_row([PM, PR], ["KPI: late orders", "KPI: carrier days"]) + [
                ("sheet", "Routes: same distance", 0, B0, 60000, 40000),
                ("sheet", "Routes: stages", 0, B0 + 40000, 60000, 100000 - B0 - 40000),
                ("sheet", "Routes: states", 60000, B0, 40000, 100000 - B0),
                ("legend", "Routes: states", "[federated.ord20].[usr:late_rate:qk]", 83000, 100000 - 9000, 16000, 7000)]),
    dict(name="Sellers", header_h=HB, title="Sellers",
         subtitle="Which sellers hand parcels to the carrier late, and which should the team act on first?",
         zones=top_row([PM, PR], ["KPI: miss rate", "KPI: seller late rate"]) + [
                ("sheet", "Sellers: priority", 0, B0, 60000, 100000 - B0),
                ("sheet", "Sellers: ranking", 60000, B0, 40000, 47000),
                ("sheet", "Sellers: deadline", 60000, B0 + 47000, 40000, 100000 - B0 - 47000)]),
]
ACTIONS = [
    dict(caption="Click a state to filter the monthly late rate", dashboard="Overview", source="Overview: routes card",
         exclude=["Overview: customer card", "Overview: sellers card", "Overview: gauge"]),
    dict(caption="Click a state to filter the review charts", dashboard="Customer impact", source="Customer: map",
         exclude=["KPI: review", "KPI: buffer"]),
    dict(caption="Click a state to filter the stage chart", dashboard="Routes & carriers", source="Routes: states",
         exclude=["Routes: same distance", "KPI: late orders", "KPI: carrier days"]),
    dict(caption="Click a seller to see their late rates", dashboard="Sellers", source="Sellers: priority",
         exclude=["Sellers: ranking", "KPI: miss rate", "KPI: seller late rate"]),
    dict(caption="Click a seller in the ranking to see their late rates", dashboard="Sellers", source="Sellers: ranking",
         exclude=["Sellers: priority", "KPI: miss rate", "KPI: seller late rate"]),
]
DSS = [od, sg]
xml = workbook_multi(DSS, sheets, dashboards, params=[PM, PR, PT, PX, PY], size=(1366, 768), actions=ACTIONS)
open(os.path.join(OUT_DIR, NAME + ".twb"), "w").write(xml)
for d_ in DSS:
    d_.write_hyper(os.path.join(OUT_DIR, d_.filename), os.path.join(OUT_DIR, d_.caption + ".hyper"))
print("Wrote", os.path.join(OUT_DIR, NAME + ".twb"), "and", len(DSS), "extracts")

# Packaged workbook with the data inside: publish this one to Tableau Public.
packed = xml.replace(f'dbname="{D}/', 'dbname="Data/Extracts/').replace(f'directory="{D}"', 'directory="Data/olist"')
with zipfile.ZipFile(os.path.join(OUT_DIR, NAME + ".twbx"), "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr(NAME + ".twb", packed)
    for d_ in DSS:
        z.write(os.path.join(OUT_DIR, d_.caption + ".hyper"), f"Data/Extracts/{d_.caption}.hyper")
        z.write(os.path.join(OUT_DIR, d_.filename), f"Data/olist/{d_.filename}")
print("Wrote", os.path.join(OUT_DIR, NAME + ".twbx"), "(packaged, for publishing)")
