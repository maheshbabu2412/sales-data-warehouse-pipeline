-- Reporting views over the star schema (executed after every load).
DROP VIEW IF EXISTS vw_daily_sales;
CREATE VIEW vw_daily_sales AS
SELECT d.full_date, d.year_month,
       COUNT(DISTINCT CASE WHEN f.is_cancellation = 0 THEN f.invoice_no END) AS orders,
       ROUND(SUM(f.line_amount), 2) AS net_revenue_gbp,
       SUM(f.is_cancellation) AS cancellation_lines
FROM fact_sales f JOIN dim_date d ON d.date_key = f.date_key
GROUP BY d.full_date, d.year_month;

DROP VIEW IF EXISTS vw_sales_enriched;
CREATE VIEW vw_sales_enriched AS
SELECT f.sales_key, f.invoice_no, f.invoice_datetime, d.year_month,
       c.customer_id, p.stock_code, p.description, co.country,
       f.quantity, f.unit_price, f.line_amount, f.is_cancellation
FROM fact_sales f
JOIN dim_date d     ON d.date_key = f.date_key
JOIN dim_customer c ON c.customer_key = f.customer_key
JOIN dim_product p  ON p.product_key = f.product_key
JOIN dim_country co ON co.country_key = f.country_key;
