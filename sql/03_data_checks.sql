-- =====================================================================
-- 03_data_checks.sql : checks to run before trusting the report.
-- Every query should return 0. Anything else needs a look.
-- =====================================================================

-- 1. Sales for SKUs missing from the master (they would be left out of the report)
SELECT 'sales_sku_not_in_master' AS check_name, COUNT(DISTINCT d.sku) AS problems
FROM daily_sales d LEFT JOIN sku_master m ON m.sku = d.sku
WHERE m.sku IS NULL

UNION ALL
-- 2. SKUs in the master with no stock row (treated as zero stock)
SELECT 'master_sku_without_stock_row', COUNT(*)
FROM sku_master m LEFT JOIN inventory i ON i.sku = m.sku
WHERE i.sku IS NULL

UNION ALL
-- 3. Negative stock
SELECT 'negative_stock', COUNT(*) FROM inventory WHERE stock_qty < 0

UNION ALL
-- 4. Production received more than issued
SELECT 'received_more_than_issued', COUNT(*) FROM production_orders WHERE received_qty > issued_qty

UNION ALL
-- 5. Open orders that are fully received (status should be Closed)
SELECT 'open_but_fully_received', COUNT(*) FROM production_orders
WHERE status = 'Open' AND received_qty >= issued_qty

UNION ALL
-- 6. Duplicate sales rows (same day, portal and SKU loaded twice)
SELECT 'duplicate_sales_rows', COUNT(*) FROM (
    SELECT sale_date, portal, sku FROM daily_sales
    GROUP BY sale_date, portal, sku HAVING COUNT(*) > 1
)

UNION ALL
-- 7. Days with no sales at all inside the window (a missing file?)
SELECT 'days_without_any_sales', COUNT(*) FROM (
    WITH RECURSIVE days(d) AS (
        SELECT date((SELECT as_of FROM v_settings), '-89 days')
        UNION ALL SELECT date(d, '+1 day') FROM days WHERE d < (SELECT as_of FROM v_settings)
    )
    SELECT d FROM days WHERE d NOT IN (SELECT DISTINCT sale_date FROM daily_sales)
);
