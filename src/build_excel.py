"""Build excel/olist_delivery_kpis.xlsx: a KPI workbook with live formulas.

Raw counts are written as values; every rate and total is an Excel formula,
so the workbook can be updated by pasting new monthly rows.
"""
from pathlib import Path

import duckdb
from openpyxl import Workbook
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

con = duckdb.connect("data/olist.duckdb", read_only=True)
OUT = Path("excel/olist_delivery_kpis.xlsx")
HEAD = PatternFill("solid", fgColor="0E3D7E")
WHITE = Font(color="FFFFFF", bold=True)
BOLD = Font(bold=True)


def table(ws, df, row=1):
    for j, c in enumerate(df.columns, 1):
        cell = ws.cell(row, j, c)
        cell.fill, cell.font = HEAD, WHITE
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for i, rec in enumerate(df.itertuples(index=False), row + 1):
        for j, v in enumerate(rec, 1):
            ws.cell(i, j, v.item() if hasattr(v, "item") else v)
    ws.freeze_panes = ws.cell(row + 1, 1)
    for j in range(1, len(df.columns) + 1):
        ws.column_dimensions[get_column_letter(j)].width = 15
    ws.row_dimensions[row].height = 32
    return row + len(df)


wb = Workbook()

# ---- Monthly -------------------------------------------------------------
m = con.sql("""
SELECT strftime(DATE_TRUNC('month', purchased_at), '%Y-%m') AS month,
       COUNT(*) AS orders,
       SUM(is_late::INT) AS late_orders,
       SUM(seller_missed_handoff::INT) AS missed_handoffs,
       ROUND(AVG(review_score), 2) AS avg_review,
       ROUND(MEDIAN(seller_days), 1) AS median_seller_days,
       ROUND(MEDIAN(carrier_days), 1) AS median_carrier_days,
       ROUND(AVG(promised_days), 1) AS avg_promised_days
FROM fact_orders WHERE purchased_at >= '2017-01-01' GROUP BY 1 ORDER BY 1""").df()
ws = wb.active; ws.title = "Monthly"
last = table(ws, m)
ws.cell(1, 9, "late_rate").fill, ws.cell(1, 10, "missed_handoff_rate").fill = HEAD, HEAD
ws.cell(1, 9).font = ws.cell(1, 10).font = WHITE
for r in range(2, last + 1):
    ws.cell(r, 9, f"=C{r}/B{r}").number_format = "0.0%"
    ws.cell(r, 10, f"=D{r}/B{r}").number_format = "0.0%"
ws.conditional_formatting.add(f"I2:I{last}", ColorScaleRule(start_type="min", start_color="FFFFFF",
                                                             end_type="max", end_color="D9534F"))
m_last = last

# ---- States --------------------------------------------------------------
s = con.sql("""
SELECT customer_state AS state, COUNT(*) AS orders, SUM(is_late::INT) AS late_orders,
       ROUND(MEDIAN(total_days), 1) AS median_delivery_days,
       ROUND(AVG(promised_days), 1) AS avg_promised_days,
       ROUND(MEDIAN(distance_km), 0) AS median_distance_km,
       ROUND(AVG(freight_share), 3) AS freight_share_of_basket,
       ROUND(AVG(review_score), 2) AS avg_review
FROM fact_orders GROUP BY 1 ORDER BY late_orders DESC""").df()
ws = wb.create_sheet("States")
last = table(ws, s)
for j, h in [(9, "late_rate"), (10, "share_of_all_late")]:
    ws.cell(1, j, h).fill = HEAD; ws.cell(1, j).font = WHITE
for r in range(2, last + 1):
    ws.cell(r, 9, f"=C{r}/B{r}").number_format = "0.0%"
    ws.cell(r, 10, f"=C{r}/SUM($C$2:$C${last})").number_format = "0.0%"
    ws.cell(r, 7).number_format = "0.0%"
ws.conditional_formatting.add(f"I2:I{last}", ColorScaleRule(start_type="min", start_color="FFFFFF",
                                                             end_type="max", end_color="D9534F"))
s_last = last

# ---- Seller watchlist ----------------------------------------------------
w = con.sql(open("sql/04_seller_watchlist.sql").read()).df()
ws = wb.create_sheet("Seller watchlist")
last = table(ws, w[["rank", "seller_id", "seller_state", "orders", "missed_handoffs", "late_rate",
                    "median_days_to_ship", "avg_review", "cumulative_share_of_misses"]])
ws.column_dimensions["B"].width = 36
for r in range(2, last + 1):
    ws.cell(r, 6).number_format = "0.0%"; ws.cell(r, 9).number_format = "0.0%"

# ---- KPI summary (first sheet) -------------------------------------------
ws = wb.create_sheet("KPI summary", 0)
ws["A1"] = "Olist delivery performance: KPI summary"; ws["A1"].font = Font(bold=True, size=14)
ws["A2"] = "Delivered orders, Jan 2017 - Aug 2018. All figures are formulas on the other sheets."
rows = [
    ("Orders delivered", f"=SUM(Monthly!B2:B{m_last})", "#,##0"),
    ("Late orders (after promised date)", f"=SUM(Monthly!C2:C{m_last})", "#,##0"),
    ("Late rate", "=B5/B4", "0.0%"),
    ("Orders handed to carrier after seller deadline", f"=SUM(Monthly!D2:D{m_last})", "#,##0"),
    ("Missed hand-off rate", "=B7/B4", "0.0%"),
    ("Worst month for lateness", f"=INDEX(Monthly!A2:A{m_last},MATCH(MAX(Monthly!I2:I{m_last}),Monthly!I2:I{m_last},0))", "@"),
    ("Late rate in worst month", f"=MAX(Monthly!I2:I{m_last})", "0.0%"),
    ("Share of late orders from SP + RJ", f"=SUMIF(States!A2:A{s_last},\"SP\",States!J2:J{s_last})+SUMIF(States!A2:A{s_last},\"RJ\",States!J2:J{s_last})", "0.0%"),
    ("Late rate, Rio de Janeiro (RJ)", f"=INDEX(States!I2:I{s_last},MATCH(\"RJ\",States!A2:A{s_last},0))", "0.0%"),
    ("Late rate, São Paulo (SP)", f"=INDEX(States!I2:I{s_last},MATCH(\"SP\",States!A2:A{s_last},0))", "0.0%"),
    ("Sellers needed for half of missed hand-offs", "=COUNTIF('Seller watchlist'!I:I,\"<0.5\")+1", "0"),
]
for i, (label, formula, fmt) in enumerate(rows, 4):
    ws.cell(i, 1, label)
    c = ws.cell(i, 2, formula); c.number_format = fmt; c.font = BOLD
ws.column_dimensions["A"].width = 48; ws.column_dimensions["B"].width = 16

# ---- Notes ---------------------------------------------------------------
ws = wb.create_sheet("Definitions")
for i, (k, v) in enumerate([
    ("Late", "Delivered to the customer after the estimated (promised) delivery date shown at purchase."),
    ("Missed hand-off", "Seller handed the parcel to the carrier after the shipping_limit_date agreed with Olist."),
    ("Seller days", "Purchase to hand-off to carrier."),
    ("Carrier days", "Hand-off to delivery to the customer."),
    ("Freight share", "Freight / (item value + freight) for the order."),
    ("Source", "Olist Brazilian e-commerce public dataset (Kaggle), built with sql/01_build_model.sql."),
], 1):
    ws.cell(i, 1, k).font = BOLD; ws.cell(i, 2, v)
ws.column_dimensions["A"].width = 18; ws.column_dimensions["B"].width = 100

OUT.parent.mkdir(exist_ok=True)
wb.save(OUT)
print("saved", OUT)
