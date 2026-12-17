"""
Build the Days-of-Supply database and export the reports.

    python src/build_db.py               # uses data/*.csv, writes dos.db and output/*.csv
    python src/build_db.py --cover 60    # try a different target cover (days)

Steps: create tables (sql/01) -> load CSVs -> create views (sql/02)
-> run data checks (sql/03) -> export each report view to output/.
"""
import argparse
import csv
import os
import sqlite3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA, SQL, OUT = (os.path.join(ROOT, p) for p in ("data", "sql", "output"))

TABLES = {
    "sku_master": "sku_master.csv",
    "daily_sales": "daily_sales.csv",
    "inventory": "inventory.csv",
    "production_orders": "production_orders.csv",
}
REPORTS = ["v_days_of_supply", "v_production_plan", "v_order_review", "v_style_summary", "v_portal_mix"]


def run_sql_file(con, name):
    with open(os.path.join(SQL, name), encoding="utf-8") as f:
        con.executescript(f.read())


def load_csv(con, table, filename):
    with open(os.path.join(DATA, filename), newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    header, body = rows[0], rows[1:]
    marks = ",".join("?" * len(header))
    con.executemany(f"INSERT INTO {table} ({','.join(header)}) VALUES ({marks})", body)
    return len(body)


def build(db_path=":memory:", cover_days=None):
    con = sqlite3.connect(db_path)
    run_sql_file(con, "01_schema.sql")
    for table, filename in TABLES.items():
        load_csv(con, table, filename)
    if cover_days:
        con.execute("UPDATE params SET value = ? WHERE key = 'cover_days'", (cover_days,))
    run_sql_file(con, "02_views.sql")
    con.commit()
    return con


def data_checks(con):
    with open(os.path.join(SQL, "03_data_checks.sql"), encoding="utf-8") as f:
        return con.execute(f.read()).fetchall()


def export(con, view):
    cur = con.execute(f"SELECT * FROM {view}")
    cols = [c[0] for c in cur.description]
    rows = cur.fetchall()
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f"{view.removeprefix('v_')}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(rows)
    return len(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(ROOT, "dos.db"))
    ap.add_argument("--cover", type=float, help="target cover in days (default 45)")
    a = ap.parse_args()

    if os.path.exists(a.db):
        os.remove(a.db)
    con = build(a.db, a.cover)

    print("DATA CHECKS (all should be 0)")
    for name, n in data_checks(con):
        print(f"  {'OK ' if n == 0 else '!! '} {name:32s} {n}")

    s = con.execute("SELECT as_of, velocity_days, cover_days FROM v_settings").fetchone()
    print(f"\nREPORT DATE {s[0]} | velocity window {s[1]:.0f} days | target cover {s[2]:.0f} days\n")

    print("STOCK STATUS")
    for status, n, stock in con.execute(
            "SELECT stock_status, COUNT(*), SUM(stock_qty) FROM v_days_of_supply GROUP BY 1 ORDER BY 1"):
        print(f"  {status[2:]:15s} {n:3d} SKUs  {stock:6,d} pcs")

    n, pcs = con.execute("SELECT COUNT(*), COALESCE(SUM(produce_qty), 0) FROM v_production_plan").fetchone()
    print(f"\nPRODUCTION PLAN  {n} SKUs, {pcs:,} pieces to produce")
    for row in con.execute("SELECT priority, sku, stock_status, days_incl_pending, produce_qty "
                           "FROM v_production_plan LIMIT 5"):
        p, sku, st, d, q = row
        print(f"  #{p:<3d} {sku:18s} {st[2:]:15s} cover {('-' if d is None else f'{d:.1f}'):>5s} days  -> make {q}")

    print("\nORDERS TO REVIEW (SKU already overstocked or not selling)")
    for po, sku, pend, why in con.execute("SELECT po_id, sku, pending_qty, suggestion FROM v_order_review"):
        print(f"  {po}  {sku:18s} {pend:4d} pcs in production  -> {why}")

    print()
    for v in REPORTS:
        print(f"  wrote output/{v.removeprefix('v_')}.csv ({export(con, v)} rows)")
    con.close()


if __name__ == "__main__":
    main()
