-- =====================================================================
-- 02_views.sql : the Days-of-Supply model, one view per step
--
--   v_settings         planning settings in one row
--   v_velocity         SKU sales: last 7 / 30 / 90 days, average per day, trend
--   v_pending          open production per SKU (issued but not yet received)
--   v_days_of_supply   stock, days of supply, status band  <- main report
--   v_production_plan  how many pieces to produce, in priority order
--   v_portal_mix       portal share of each style's sales (last 30 days)
--   v_style_summary    the same report rolled up to style level
--   v_order_review     open production orders for SKUs that don't need more stock
-- =====================================================================

DROP VIEW IF EXISTS v_settings;
DROP VIEW IF EXISTS v_velocity;
DROP VIEW IF EXISTS v_pending;
DROP VIEW IF EXISTS v_days_of_supply;
DROP VIEW IF EXISTS v_production_plan;
DROP VIEW IF EXISTS v_portal_mix;
DROP VIEW IF EXISTS v_style_summary;
DROP VIEW IF EXISTS v_order_review;

-- ---------------------------------------------------------------------
CREATE VIEW v_settings AS
SELECT
    date(MAX(CASE WHEN key = 'as_of_julian'  THEN value END)) AS as_of,
    MAX(CASE WHEN key = 'velocity_days'      THEN value END)  AS velocity_days,
    MAX(CASE WHEN key = 'cover_days'         THEN value END)  AS cover_days,
    MAX(CASE WHEN key = 'low_days'           THEN value END)  AS low_days,
    MAX(CASE WHEN key = 'critical_days'      THEN value END)  AS critical_days
FROM params;

-- ---------------------------------------------------------------------
-- Sales per SKU over three windows. Every SKU in the master appears,
-- even with zero sales (LEFT JOIN), so slow movers are not lost.
CREATE VIEW v_velocity AS
WITH s AS (SELECT * FROM v_settings),
sales AS (
    SELECT
        d.sku,
        SUM(CASE WHEN d.sale_date >  date(s.as_of, '-7 days')  THEN d.qty ELSE 0 END) AS qty_7d,
        SUM(CASE WHEN d.sale_date >  date(s.as_of, '-' || CAST(s.velocity_days AS INT) || ' days')
                 THEN d.qty ELSE 0 END)                                              AS qty_window,
        SUM(CASE WHEN d.sale_date >  date(s.as_of, '-90 days') THEN d.qty ELSE 0 END) AS qty_90d,
        SUM(CASE WHEN d.sale_date >  date(s.as_of, '-' || CAST(s.velocity_days AS INT) || ' days')
                 THEN d.amount ELSE 0 END)                                           AS amount_window
    FROM daily_sales d CROSS JOIN s
    WHERE d.sale_date <= s.as_of
    GROUP BY d.sku
)
SELECT
    m.sku, m.style, m.style_name, m.colour, m.size, m.category, m.season,
    COALESCE(x.qty_7d, 0)                                  AS qty_7d,
    COALESCE(x.qty_window, 0)                              AS qty_30d,
    COALESCE(x.qty_90d, 0)                                 AS qty_90d,
    COALESCE(x.amount_window, 0)                           AS amount_30d,
    ROUND(COALESCE(x.qty_window, 0) * 1.0 / s.velocity_days, 2) AS avg_daily_30d,
    ROUND(COALESCE(x.qty_7d, 0) / 7.0, 2)                  AS avg_daily_7d,
    -- trend: last week's pace vs the 30-day pace (+20% = selling faster lately)
    CASE WHEN COALESCE(x.qty_window, 0) = 0 THEN NULL
         ELSE ROUND(100.0 * ((x.qty_7d / 7.0) / (x.qty_window * 1.0 / s.velocity_days) - 1), 0)
    END                                                    AS trend_pct
FROM sku_master m
CROSS JOIN v_settings s
LEFT JOIN sales x ON x.sku = m.sku;

-- ---------------------------------------------------------------------
-- Pieces still in production (issued for cutting, not yet received).
CREATE VIEW v_pending AS
SELECT sku,
       SUM(issued_qty - received_qty) AS pending_qty,
       COUNT(*)                       AS open_orders
FROM production_orders
WHERE status = 'Open'
GROUP BY sku;

-- ---------------------------------------------------------------------
-- Main report: days of supply and stock status per SKU.
CREATE VIEW v_days_of_supply AS
WITH base AS (
    SELECT
        v.*,
        COALESCE(i.stock_qty, 0)    AS stock_qty,
        COALESCE(p.pending_qty, 0)  AS pending_qty
    FROM v_velocity v
    LEFT JOIN inventory i ON i.sku = v.sku
    LEFT JOIN v_pending p ON p.sku = v.sku
)
SELECT
    b.sku, b.style, b.style_name, b.colour, b.size, b.category, b.season,
    b.qty_7d, b.qty_30d, b.avg_daily_30d, b.trend_pct,
    b.stock_qty, b.pending_qty,
    CASE WHEN b.avg_daily_30d > 0 THEN ROUND(b.stock_qty / b.avg_daily_30d, 1) END
        AS days_of_supply,
    CASE WHEN b.avg_daily_30d > 0 THEN ROUND((b.stock_qty + b.pending_qty) / b.avg_daily_30d, 1) END
        AS days_incl_pending,
    CASE
        WHEN b.stock_qty <= 0                                  THEN '1 Out of stock'
        WHEN b.avg_daily_30d = 0                               THEN '6 No sales'
        WHEN b.stock_qty / b.avg_daily_30d <  s.critical_days  THEN '2 Under 7 days'
        WHEN b.stock_qty / b.avg_daily_30d <  s.low_days       THEN '3 Low'
        WHEN b.stock_qty / b.avg_daily_30d <= s.cover_days     THEN '4 Healthy'
        ELSE                                                        '5 Excess'
    END AS stock_status          -- number prefix keeps the bands in order when sorted
FROM base b
CROSS JOIN v_settings s;

-- ---------------------------------------------------------------------
-- Production plan: pieces needed to reach the target cover, after counting
-- stock on hand and pieces already in production. Highest urgency first.
CREATE VIEW v_production_plan AS
WITH need AS (
    SELECT
        d.*,
        f.factor                                              AS season_factor,
        ROUND(d.avg_daily_30d * f.factor * s.cover_days, 6)   AS target_raw  -- ROUND stops 108.0000001 rounding up to 109
    FROM v_days_of_supply d
    JOIN season_factor f ON f.season = d.season
    CROSS JOIN v_settings s
),
calc AS (
    SELECT
        n.*,
        -- round the target up to whole pieces
        CAST(n.target_raw AS INT) + (n.target_raw > CAST(n.target_raw AS INT)) AS target_stock,
        MAX(0, CAST(n.target_raw AS INT) + (n.target_raw > CAST(n.target_raw AS INT))
               - n.stock_qty - n.pending_qty)                                 AS produce_qty
    FROM need n
)
SELECT
    RANK() OVER (ORDER BY COALESCE(c.days_incl_pending, 9999), c.avg_daily_30d DESC) AS priority,
    c.sku, c.style_name, c.colour, c.size, c.season, c.stock_status,
    c.avg_daily_30d, c.season_factor, c.stock_qty, c.pending_qty,
    c.days_incl_pending, c.target_stock, c.produce_qty,
    -- running total of pieces per style, to size cutting lots
    SUM(c.produce_qty) OVER (PARTITION BY c.style ORDER BY c.size_order)              AS style_running_qty
FROM (SELECT calc.*,
             CASE size WHEN 'S' THEN 1 WHEN 'M' THEN 2 WHEN 'L' THEN 3 WHEN 'XL' THEN 4 ELSE 9 END AS size_order
      FROM calc) c
WHERE c.produce_qty > 0
ORDER BY priority;

-- ---------------------------------------------------------------------
-- Portal mix per style, last 30 days, with each portal's share.
CREATE VIEW v_portal_mix AS
WITH s AS (SELECT * FROM v_settings),
x AS (
    SELECT m.style, m.style_name, d.portal, SUM(d.qty) AS qty_30d, SUM(d.amount) AS amount_30d
    FROM daily_sales d
    JOIN sku_master m ON m.sku = d.sku
    CROSS JOIN s
    WHERE d.sale_date > date(s.as_of, '-' || CAST(s.velocity_days AS INT) || ' days')
      AND d.sale_date <= s.as_of
    GROUP BY m.style, m.style_name, d.portal
)
SELECT
    style, style_name, portal, qty_30d, ROUND(amount_30d, 0) AS amount_30d,
    ROUND(100.0 * qty_30d / SUM(qty_30d) OVER (PARTITION BY style), 1) AS share_pct,
    RANK() OVER (PARTITION BY style ORDER BY qty_30d DESC)             AS portal_rank
FROM x
ORDER BY style, portal_rank;

-- ---------------------------------------------------------------------
-- Style-level summary for management.
CREATE VIEW v_style_summary AS
SELECT
    style, style_name, season,
    COUNT(*)                                                 AS skus,
    SUM(qty_30d)                                             AS qty_30d,
    ROUND(SUM(avg_daily_30d), 1)                             AS avg_daily_30d,
    SUM(stock_qty)                                           AS stock_qty,
    SUM(pending_qty)                                         AS pending_qty,
    CASE WHEN SUM(avg_daily_30d) > 0
         THEN ROUND(SUM(stock_qty) / SUM(avg_daily_30d), 1) END AS days_of_supply,
    SUM(stock_status IN ('1 Out of stock', '2 Under 7 days')) AS skus_at_risk
FROM v_days_of_supply
GROUP BY style, style_name, season
ORDER BY days_of_supply;

-- ---------------------------------------------------------------------
-- Open production orders worth a second look: the SKU is already overstocked
-- or not selling, so the pieces in production may not be needed.
CREATE VIEW v_order_review AS
SELECT
    o.po_id, o.sku, o.issued_date,
    o.issued_qty - o.received_qty   AS pending_qty,
    d.stock_qty, d.avg_daily_30d, d.days_of_supply,
    substr(d.stock_status, 3)       AS stock_status,
    CASE WHEN d.avg_daily_30d = 0 THEN 'No sales in 30 days: hold or cancel'
         ELSE 'Already ' || CAST(d.days_of_supply AS INT) || ' days of stock: reduce or delay'
    END                             AS suggestion
FROM production_orders o
JOIN v_days_of_supply d ON d.sku = o.sku
WHERE o.status = 'Open'
  AND d.stock_status IN ('5 Excess', '6 No sales')
ORDER BY pending_qty DESC;
