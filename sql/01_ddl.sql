-- Sales warehouse DDL (SQLite; executed by src/warehouse.py).
-- Source: Kaggle "E-Commerce Data" (carrie1/ecommerce-data), the UCI Online
-- Retail dataset. Layers: staging (verbatim) -> cleansed modeled extracts
-- -> star schema. Extracts are modeled from the single Kaggle file; they are
-- NOT separate source systems.

CREATE TABLE IF NOT EXISTS stg_ecommerce_transactions (
    run_id INTEGER, InvoiceNo TEXT, StockCode TEXT, Description TEXT,
    Quantity TEXT, InvoiceDate TEXT, UnitPrice TEXT, CustomerID TEXT,
    Country TEXT);

-- Cleansed modeled extracts derived from the staged file.
CREATE TABLE IF NOT EXISTS cleansed_customers (
    customer_id TEXT PRIMARY KEY, country TEXT);
CREATE TABLE IF NOT EXISTS cleansed_products (
    stock_code TEXT PRIMARY KEY, description TEXT);
CREATE TABLE IF NOT EXISTS cleansed_sales (
    line_key TEXT PRIMARY KEY, invoice_no TEXT, stock_code TEXT,
    customer_id TEXT, country TEXT, invoice_datetime TEXT,
    quantity INTEGER, unit_price REAL, line_amount REAL, is_cancellation INTEGER);

-- dim_customer: SCD Type 2 on country (the only customer attribute in the
-- source). Unknown member (missing CustomerID, ~25% of real rows) is a
-- dedicated row so revenue is retained and measurable, not dropped.
CREATE TABLE IF NOT EXISTS dim_customer (
    customer_key INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id TEXT NOT NULL, country TEXT,
    effective_from TEXT NOT NULL, effective_to TEXT,
    is_current INTEGER NOT NULL DEFAULT 1, row_hash TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_dim_customer_natural
    ON dim_customer(customer_id, is_current);

-- dim_product: SCD Type 1 (latest description wins).
CREATE TABLE IF NOT EXISTS dim_product (
    product_key INTEGER PRIMARY KEY AUTOINCREMENT,
    stock_code TEXT NOT NULL UNIQUE, description TEXT);

CREATE TABLE IF NOT EXISTS dim_country (
    country_key INTEGER PRIMARY KEY AUTOINCREMENT,
    country TEXT NOT NULL UNIQUE);

CREATE TABLE IF NOT EXISTS dim_date (
    date_key INTEGER PRIMARY KEY, full_date TEXT, year INTEGER, quarter INTEGER,
    month INTEGER, month_name TEXT, day INTEGER, day_name TEXT,
    is_weekend INTEGER, year_month TEXT);

CREATE TABLE IF NOT EXISTS fact_sales (
    sales_key INTEGER PRIMARY KEY AUTOINCREMENT,
    line_key TEXT NOT NULL UNIQUE,  -- merge / idempotency key (hash of line)
    invoice_no TEXT NOT NULL,
    date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
    customer_key INTEGER NOT NULL REFERENCES dim_customer(customer_key),
    product_key INTEGER NOT NULL REFERENCES dim_product(product_key),
    country_key INTEGER NOT NULL REFERENCES dim_country(country_key),
    quantity INTEGER NOT NULL,          -- negative on cancellations
    unit_price REAL NOT NULL,           -- GBP
    line_amount REAL NOT NULL,          -- quantity * unit_price (GBP)
    is_cancellation INTEGER NOT NULL DEFAULT 0,
    invoice_datetime TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS quarantine_rejects (
    reject_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER, source_name TEXT, natural_key TEXT, reason TEXT,
    payload_json TEXT, payload_hash TEXT UNIQUE,
    rejected_at TEXT DEFAULT (datetime('now')));

CREATE TABLE IF NOT EXISTS audit_run_log (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    mode TEXT, source_label TEXT, status TEXT,
    started_at TEXT DEFAULT (datetime('now')), finished_at TEXT,
    rows_read INTEGER, rows_loaded INTEGER, rows_quarantined INTEGER,
    details_json TEXT);

CREATE TABLE IF NOT EXISTS etl_watermark (
    source_name TEXT PRIMARY KEY, watermark_value TEXT NOT NULL);
