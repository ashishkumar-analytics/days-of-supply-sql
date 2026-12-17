"""Tests for the Days-of-Supply SQL model. Run with:  pytest -q"""
import math
import os
import sqlite3
import sys
from datetime import date, timedelta

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from build_db import build, data_checks, run_sql_file  # noqa: E402

AS_OF = date(2026, 12, 16)


# ------------------------------------------------------------------ helpers
def tiny_db(sales_per_day, stock, pending=0, season="All", days=30):
    """One SKU, the same sales every day for `days` days, a stock figure and optional open production."""
    con = sqlite3.connect(":memory:")
    run_sql_file(con, "01_schema.sql")
    con.execute("INSERT INTO sku_master VALUES ('T-1','T','Test Tee','BLK','M','Men',?,499)", (season,))
    for d in range(days):
        day = (AS_OF - timedelta(days=d)).isoformat()
        if sales_per_day:
            con.execute("INSERT INTO daily_sales VALUES (?, 'Amazon', 'T-1', ?, ?)", (day, sales_per_day, sales_per_day * 300))
    con.execute("INSERT INTO inventory VALUES (?, 'T-1', ?)", (AS_OF.isoformat(), stock))
    if pending:
        con.execute("INSERT INTO production_orders VALUES ('PO-1','T-1',?,?,0,'Open')", (AS_OF.isoformat(), pending))
    run_sql_file(con, "02_views.sql")
    return con


def dos_row(con):
    cur = con.execute("SELECT * FROM v_days_of_supply WHERE sku = 'T-1'")
    return dict(zip([c[0] for c in cur.description], cur.fetchone()))


def plan_qty(con):
    r = con.execute("SELECT produce_qty FROM v_production_plan WHERE sku = 'T-1'").fetchone()
    return r[0] if r else 0


# ------------------------------------------------------------------ core maths
def test_average_daily_sales_and_days_of_supply():
    con = tiny_db(sales_per_day=4, stock=100)
    r = dos_row(con)
    assert r["qty_30d"] == 120
    assert r["avg_daily_30d"] == 4.0
    assert r["days_of_supply"] == 25.0          # 100 / 4


def test_pending_production_counts_toward_cover():
    r = dos_row(tiny_db(sales_per_day=4, stock=100, pending=60))
    assert r["pending_qty"] == 60
    assert r["days_incl_pending"] == 40.0       # (100 + 60) / 4


@pytest.mark.parametrize("stock,expected", [
    (0,   "1 Out of stock"),
    (20,  "2 Under 7 days"),   # 5 days
    (40,  "3 Low"),            # 10 days
    (60,  "4 Healthy"),        # exactly 15 days -> Healthy
    (180, "4 Healthy"),        # exactly 45 days (target cover) -> still Healthy
    (184, "5 Excess"),         # 46 days
])
def test_status_bands(stock, expected):
    assert dos_row(tiny_db(sales_per_day=4, stock=stock))["stock_status"] == expected


def test_no_sales_is_its_own_band():
    r = dos_row(tiny_db(sales_per_day=0, stock=50))
    assert r["stock_status"] == "6 No sales"
    assert r["days_of_supply"] is None          # no divide-by-zero


# ------------------------------------------------------------------ production plan
def test_production_need():
    # target = 4/day x 45 days = 180; have 100 + 30 pending -> make 50
    assert plan_qty(tiny_db(sales_per_day=4, stock=100, pending=30)) == 50


def test_no_production_when_covered():
    assert plan_qty(tiny_db(sales_per_day=4, stock=200)) == 0


def test_season_factor_and_round_up():
    # summer factor 1.2: 3/day x 1.2 x 45 = 162 -> make 162 - 10 = 152
    assert plan_qty(tiny_db(sales_per_day=3, stock=10, season="Summer")) == 152
    # winter factor 0.8: 3 x 0.8 x 45 = 108 -> make 98
    assert plan_qty(tiny_db(sales_per_day=3, stock=10, season="Winter")) == 98


def test_changing_cover_days_changes_plan():
    con = tiny_db(sales_per_day=4, stock=100)
    con.execute("DROP VIEW v_production_plan")  # rebuild views after editing params
    con.execute("UPDATE params SET value = 60 WHERE key = 'cover_days'")
    run_sql_file(con, "02_views.sql")
    assert plan_qty(con) == 140                 # 4 x 60 - 100


# ------------------------------------------------------------------ full sample data
@pytest.fixture(scope="module")
def full():
    return build()


def test_sample_data_passes_checks(full):
    assert all(n == 0 for _, n in data_checks(full))


def test_every_sku_reported_once(full):
    n_master = full.execute("SELECT COUNT(*) FROM sku_master").fetchone()[0]
    n_report, n_distinct = full.execute("SELECT COUNT(*), COUNT(DISTINCT sku) FROM v_days_of_supply").fetchone()
    assert n_master == n_report == n_distinct


def test_portal_shares_add_up_to_100(full):
    for style, total in full.execute("SELECT style, SUM(share_pct) FROM v_portal_mix GROUP BY style"):
        assert math.isclose(total, 100, abs_tol=0.5), style


def test_plan_priority_starts_with_most_urgent(full):
    first = full.execute("SELECT stock_status FROM v_production_plan ORDER BY priority LIMIT 1").fetchone()[0]
    assert first in ("1 Out of stock", "2 Under 7 days")


def test_order_review_flags_overstocked_sku():
    # 4/day, 300 in stock = 75 days (Excess) and 100 more in production -> flagged
    con = tiny_db(sales_per_day=4, stock=300, pending=100)
    rows = con.execute("SELECT sku, pending_qty FROM v_order_review").fetchall()
    assert rows == [("T-1", 100)]
