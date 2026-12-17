-- =====================================================================
-- 01_schema.sql : tables for the Days-of-Supply model (SQLite)
-- =====================================================================

DROP TABLE IF EXISTS sku_master;
DROP TABLE IF EXISTS daily_sales;
DROP TABLE IF EXISTS inventory;
DROP TABLE IF EXISTS production_orders;
DROP TABLE IF EXISTS params;
DROP TABLE IF EXISTS season_factor;

-- One row per SKU. Only SKUs in this master are planned.
CREATE TABLE sku_master (
    sku         TEXT PRIMARY KEY,
    style       TEXT NOT NULL,
    style_name  TEXT NOT NULL,
    colour      TEXT NOT NULL,
    size        TEXT NOT NULL,
    category    TEXT NOT NULL,
    season      TEXT NOT NULL CHECK (season IN ('All', 'Summer', 'Winter')),
    mrp         REAL NOT NULL
);

-- Day x portal x SKU sales, already cleaned from each marketplace's order report.
CREATE TABLE daily_sales (
    sale_date   TEXT    NOT NULL,          -- YYYY-MM-DD
    portal      TEXT    NOT NULL,
    sku         TEXT    NOT NULL,
    qty         INTEGER NOT NULL CHECK (qty >= 0),
    amount      REAL    NOT NULL
);
CREATE INDEX ix_sales_sku_date ON daily_sales (sku, sale_date);

-- Stock on hand at the warehouse on the snapshot date.
CREATE TABLE inventory (
    snapshot_date TEXT    NOT NULL,
    sku           TEXT    NOT NULL,
    stock_qty     INTEGER NOT NULL
);

-- Production orders: pieces issued for cutting, received back after stitching.
CREATE TABLE production_orders (
    po_id         TEXT PRIMARY KEY,
    sku           TEXT    NOT NULL,
    issued_date   TEXT    NOT NULL,
    issued_qty    INTEGER NOT NULL,
    received_qty  INTEGER NOT NULL DEFAULT 0,
    status        TEXT    NOT NULL CHECK (status IN ('Open', 'Closed'))
);

-- Planning settings, editable without touching any query.
CREATE TABLE params (
    key    TEXT PRIMARY KEY,
    value  REAL NOT NULL,
    note   TEXT
);
INSERT INTO params VALUES
    ('as_of_julian',    julianday('2026-12-16'), 'Report date (last day of sales data)'),
    ('velocity_days',   30, 'Days of sales used for average daily sales'),
    ('cover_days',      45, 'Target stock cover; above this a SKU is Excess'),
    ('low_days',        15, 'Below this a SKU is Low'),
    ('critical_days',    7, 'Below this a SKU is Under 7 days');

-- Expected demand change for the next cover period, by season.
-- Example: heading into spring, summer styles pick up and winter styles slow down.
CREATE TABLE season_factor (
    season  TEXT PRIMARY KEY,
    factor  REAL NOT NULL
);
INSERT INTO season_factor VALUES ('All', 1.0), ('Summer', 1.2), ('Winter', 0.8);
