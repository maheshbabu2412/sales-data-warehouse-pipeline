# Data dictionary

Source: Kaggle "E-Commerce Data" by carrie1
(https://www.kaggle.com/datasets/carrie1/ecommerce-data), republishing the
UCI Online Retail dataset (Dr Daqing Chen, via UCI Machine Learning
Repository). The dataset is downloaded with the user's own Kaggle
credentials and is never committed to this repo. Local demo/test runs use
a schema-identical fixture (`src/fixture_data.py`) instead.

## Source columns (`data.csv`)

| Column | Meaning | Known quirks |
|---|---|---|
| `InvoiceNo` | invoice number; `C` prefix = cancellation | cancellations have negative quantities |
| `StockCode` | product code | non-product codes exist (`POST`, `DOT`, `M`, …) |
| `Description` | product description | sometimes blank/inconsistent per code |
| `Quantity` | units per line | negative on cancellations; rare stray negatives |
| `InvoiceDate` | invoice timestamp | `m/d/Y H:M` format in the Kaggle file |
| `UnitPrice` | price per unit, GBP | zero/negative values occur |
| `CustomerID` | customer identifier | missing on ~25% of rows |
| `Country` | customer country | mostly United Kingdom |

## Warehouse tables

| Table | Layer | Notes |
|---|---|---|
| `stg_ecommerce_transactions` | staging | verbatim rows per `run_id` |
| `cleansed_customers/products/sales` | cleansed | modeled extracts from the single file (not separate source systems) |
| `dim_customer` | dimension | SCD Type 2 on country; `UNKNOWN` member for missing CustomerID |
| `dim_product` | dimension | SCD Type 1, latest description |
| `dim_country`, `dim_date` | dimension | country; calendar 2010–2012 |
| `fact_sales` | fact | transaction lines; cancellations negative; hashed line merge key |
| `quarantine_rejects` | control | DQ failures, reason + JSON payload, deduplicated |
| `audit_run_log`, `etl_watermark` | control | run status/counts; max InvoiceDate loaded |

## Measures

- `line_amount = Quantity × UnitPrice` (GBP, negative on cancellations)
- AOV = gross (non-cancellation) revenue ÷ distinct order invoices
- Cancellation rate = cancellation lines ÷ order lines
