-- KPI queries (GBP). src/report.py parses and executes these by name marker.

-- name: headline_kpis
SELECT
    ROUND(SUM(line_amount), 2) AS net_revenue_gbp,
    ROUND(SUM(CASE WHEN is_cancellation = 0 THEN line_amount ELSE 0 END), 2)
        AS gross_revenue_gbp,
    COUNT(DISTINCT CASE WHEN is_cancellation = 0 THEN invoice_no END) AS orders,
    COUNT(CASE WHEN is_cancellation = 0 THEN 1 END) AS order_lines,
    COUNT(CASE WHEN is_cancellation = 1 THEN 1 END) AS cancellation_lines,
    ROUND(SUM(CASE WHEN is_cancellation = 0 THEN line_amount ELSE 0 END)
          / NULLIF(COUNT(DISTINCT CASE WHEN is_cancellation = 0
                           THEN invoice_no END), 0), 2) AS avg_order_value_gbp,
    ROUND(100.0 * COUNT(CASE WHEN is_cancellation = 1 THEN 1 END)
          / NULLIF(COUNT(CASE WHEN is_cancellation = 0 THEN 1 END), 0), 2)
        AS cancellation_rate_pct,
    ROUND(100.0 * SUM(CASE WHEN customer_key =
              (SELECT customer_key FROM dim_customer
               WHERE customer_id = 'UNKNOWN' AND is_current = 1)
              THEN 1 ELSE 0 END) / COUNT(*), 2) AS missing_customer_pct
FROM fact_sales;

-- name: monthly_revenue_mom_yoy
WITH monthly AS (
    SELECT d.year_month, ROUND(SUM(f.line_amount), 2) AS net_revenue_gbp
    FROM fact_sales f JOIN dim_date d ON d.date_key = f.date_key
    GROUP BY d.year_month)
SELECT year_month, net_revenue_gbp,
       ROUND(100.0 * (net_revenue_gbp - LAG(net_revenue_gbp) OVER (ORDER BY year_month))
             / NULLIF(LAG(net_revenue_gbp) OVER (ORDER BY year_month), 0), 2) AS mom_pct,
       ROUND(100.0 * (net_revenue_gbp - LAG(net_revenue_gbp, 12) OVER (ORDER BY year_month))
             / NULLIF(LAG(net_revenue_gbp, 12) OVER (ORDER BY year_month), 0), 2) AS yoy_pct
FROM monthly ORDER BY year_month;

-- name: top_products
SELECT p.stock_code, p.description, SUM(f.quantity) AS units,
       ROUND(SUM(f.line_amount), 2) AS net_revenue_gbp
FROM fact_sales f JOIN dim_product p ON p.product_key = f.product_key
WHERE f.is_cancellation = 0
GROUP BY p.stock_code, p.description
ORDER BY net_revenue_gbp DESC LIMIT 10;

-- name: revenue_by_country
SELECT co.country, COUNT(DISTINCT f.invoice_no) AS invoices,
       ROUND(SUM(f.line_amount), 2) AS net_revenue_gbp,
       ROUND(100.0 * SUM(f.line_amount)
             / NULLIF(SUM(SUM(f.line_amount)) OVER (), 0), 2) AS revenue_share_pct
FROM fact_sales f JOIN dim_country co ON co.country_key = f.country_key
GROUP BY co.country ORDER BY net_revenue_gbp DESC LIMIT 15;

-- name: top_customers
SELECT c.customer_id, c.country, COUNT(DISTINCT f.invoice_no) AS orders,
       ROUND(SUM(f.line_amount), 2) AS net_revenue_gbp
FROM fact_sales f JOIN dim_customer c ON c.customer_key = f.customer_key
WHERE c.customer_id <> 'UNKNOWN' AND f.is_cancellation = 0
GROUP BY c.customer_id, c.country
ORDER BY net_revenue_gbp DESC LIMIT 10;

-- name: data_quality_summary
SELECT reason, COUNT(*) AS rejects FROM quarantine_rejects
GROUP BY reason ORDER BY rejects DESC;
