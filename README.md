# 📦 Days-of-Supply & Production Planning in SQL

**Answers the daily question every fashion brand has: which SKUs will run out, and how many pieces should we produce?**

The model combines marketplace sales, warehouse stock and open production orders. For every SKU it calculates **sales velocity**, **days of supply** and a **stock status**, then builds a **production plan** in priority order. It also flags production orders for SKUs that are already overstocked.

It's written in plain **SQL** (CTEs, window functions, views) on SQLite, so it runs anywhere with Python and needs no database server. The same logic ports to BigQuery, PostgreSQL or MySQL with small syntax changes.

> I built the same planning logic at work as a Google Sheets + Apps Script panel connected to our production system. This repo is a clean, from-scratch version on **synthetic data**, written in SQL.

![Dashboard](docs/dashboard.png)

---

## 🔍 What it answers

| Question | View |
|---|---|
| How fast is each SKU selling, and is it speeding up or slowing down? | `v_velocity` |
| How many days will current stock last? With production included? | `v_days_of_supply` |
| Which SKUs are out of stock, at risk, healthy or overstocked? | `v_days_of_supply` |
| How many pieces should we produce, and which first? | `v_production_plan` |
| Which open production orders should we reduce or cancel? | `v_order_review` |
| Which portals sell each style? | `v_portal_mix` |
| How is each style doing overall? | `v_style_summary` |

---

## 🧮 The logic

**1. Sales velocity:** average pieces sold per day over the last 30 days, across all portals. A 7-day pace is compared with it to show the trend (`+20%` means selling faster lately).

**2. Days of supply:**

```
days_of_supply     = stock on hand / average daily sales
days_incl_pending  = (stock on hand + pieces in production) / average daily sales
```

**3. Stock status** (thresholds are settings in the `params` table):

| Status | Rule |
|---|---|
| Out of stock | stock = 0 |
| Under 7 days | days of supply < 7 |
| Low | 7 to under 15 days |
| Healthy | 15 to 45 days (the target cover) |
| Excess | more than 45 days |
| No sales | in stock but nothing sold in 30 days |

**4. Production plan:**

```
target stock  = average daily sales × season factor × target cover days   (rounded up)
produce       = target stock − stock on hand − pieces already in production   (never below 0)
```

The **season factor** adjusts for what's coming: before spring, summer styles get `1.2` and winter styles `0.8`. Change it in the `season_factor` table. The plan is ranked by urgency: lowest cover (including production) first, then faster sellers. A running total per style helps size cutting lots.

**5. Order review:** open production orders for SKUs that are already **Excess** or have **No sales**, with a suggestion to reduce, delay or cancel.

---

## 📊 Sample results

```
REPORT DATE 2026-12-16 | velocity window 30 days | target cover 45 days

STOCK STATUS
  Out of stock      5 SKUs       0 pcs
  Under 7 days      8 SKUs      39 pcs
  Low               9 SKUs     234 pcs
  Healthy          13 SKUs   1,047 pcs
  Excess           12 SKUs   1,901 pcs
  No sales          1 SKUs      85 pcs

PRODUCTION PLAN  26 SKUs, 1,820 pieces to produce
  #1   DW-HOOD-MRN-M      Out of stock    cover   0.0 days  -> make 120
  #2   DW-TSH-BLK-XL      Out of stock    cover   0.0 days  -> make 141
  #3   DW-POLO-OLV-L      Out of stock    cover   0.0 days  -> make 123

ORDERS TO REVIEW (SKU already overstocked or not selling)
  PO-1002  DW-TRK-GRY-S        250 pcs in production  -> Already 187 days of stock: reduce or delay
  PO-1006  DW-TSH-WHT-M        150 pcs in production  -> No sales in 30 days: hold or cancel
```

**What a planner takes from this:**
- **13 SKUs** are out of stock or under a week of cover, so they lead the production plan.
- **12 SKUs** hold more than 45 days of stock: **1,901 pieces**, more than all the Healthy SKUs together. That money could fund the out-of-stock sizes instead.
- **400 pieces** in production are going to SKUs that don't need them. Reviewing those two orders frees capacity for the out-of-stock SKUs.

---

## 🚀 Run it

```bash
git clone https://github.com/ashishkumar-analytics/days-of-supply-sql.git
cd days-of-supply-sql
pip install -r requirements.txt

python data/make_data.py        # (optional) regenerate the fake data
python src/build_db.py          # build dos.db, run checks, export reports to output/
python src/build_db.py --cover 60   # try a 60-day target cover
python src/make_charts.py       # redraw docs/dashboard.png
pytest -q                       # 18 tests
```

Open `dos.db` in any SQLite tool (DB Browser for SQLite, DBeaver, VS Code) to query the views directly, or connect Power BI / Excel to the CSVs in `output/`.

---

## ✅ Data checks

`sql/03_data_checks.sql` runs before the report. Each check should return 0:

- sales for SKUs missing from the master
- SKUs with no stock row
- negative stock
- production received more than issued
- open orders that are fully received
- duplicate sales rows (a file loaded twice)
- days with no sales at all (a missing file)

## 🧪 Tests

18 tests cover the maths on hand-built examples: velocity, days of supply, every status boundary (exactly 15 and exactly 45 days), the no-sales case (no divide-by-zero), production quantity, season factors, round-up, changing the cover setting and the order-review flag. The tests caught a real bug: `3 × 0.8 × 45` came out as `108.00000000000001` and rounded up to 109 pieces. The target is now rounded before the round-up.

---

## 🗂️ Project structure

```
days-of-supply-sql/
├── sql/
│   ├── 01_schema.sql        # tables, settings (params) and season factors
│   ├── 02_views.sql         # the model: velocity → days of supply → plan → review
│   └── 03_data_checks.sql   # data-quality checks
├── src/
│   ├── build_db.py          # builds the database, runs checks, exports CSVs
│   └── make_charts.py       # dashboard image
├── data/
│   ├── make_data.py         # generates the synthetic data
│   └── *.csv                # SKU master, daily sales, inventory, production orders
├── output/                  # exported reports (CSV)
├── docs/dashboard.png
└── tests/test_dos.py
```

## 🗃️ Data model

| Table | Grain | Key columns |
|---|---|---|
| `sku_master` | one row per SKU | style, colour, size, category, season, MRP |
| `daily_sales` | day × portal × SKU | qty, amount (90 days, 5 portals) |
| `inventory` | SKU on the snapshot date | stock_qty |
| `production_orders` | one row per order | issued_qty, received_qty, status |
| `params` | one row per setting | velocity window, cover days, band limits |
| `season_factor` | one row per season | demand multiplier |

---

## 🛣️ Next steps

- [ ] Port the views to BigQuery and schedule a daily refresh
- [ ] Size-wise production plan by month (size curve per style)
- [ ] Combo packs counted as pieces or as combo units
- [ ] Power BI dashboard on the exported tables

## 🔒 Data note

All data is **synthetic**, generated by `data/make_data.py`. The brand "DemoWear", SKUs, sales, stock and production orders are made up. No real company data is included.

## 👤 Author

**Ashish Kumar**, Senior Data Analyst (e-commerce analytics)
[GitHub](https://github.com/ashishkumar-analytics) · [Email](mailto:ak8538376@gmail.com)
