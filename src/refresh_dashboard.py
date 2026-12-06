"""Rebuild the Tableau dashboard from the raw Olist CSVs in one command.

1. Put the Olist CSVs (the 9 Kaggle files, or a newer export with the same columns) in the raw folder.
2. Run:  python src/refresh_dashboard.py --raw <raw folder> --out <dashboard folder>
3. Open <dashboard folder>/olist_delivery_dashboard.twbx in Tableau Public and republish under the same name.

Every number and date label on the dashboard is recomputed from the data.
"""
import argparse
import subprocess
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", default="data/raw", help="folder with the Olist CSVs")
    ap.add_argument("--out", default="tableau/dashboard", help="folder for the dashboard CSVs, extracts and workbook")
    a = ap.parse_args()
    raw = Path(a.raw).expanduser().resolve()
    out = Path(a.out).expanduser().resolve()
    if not (raw / "olist_orders_dataset.csv").exists():
        sys.exit(f"olist_orders_dataset.csv not found in {raw}")
    print(">> building fact_orders from", raw)
    sql = (ROOT / "sql/01_build_model.sql").read_text().replace("data/raw/", raw.as_posix() + "/")
    (ROOT / "data").mkdir(exist_ok=True)
    con = duckdb.connect(str(ROOT / "data/olist.duckdb"))
    con.execute(sql)
    con.close()
    py = sys.executable
    for cmd in [[py, "src/dashboard_data.py", str(out)], [py, "dashboard/build_olist.py", str(out)]]:
        print("\n>>", Path(cmd[1]).name)
        subprocess.run(cmd, cwd=ROOT, check=True)
    print(f"\nDone. Open {out / 'olist_delivery_dashboard.twbx'} in Tableau Public.")


if __name__ == "__main__":
    main()
