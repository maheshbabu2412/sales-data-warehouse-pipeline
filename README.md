# Sales Data Warehouse & Automated Reporting Pipeline

A runnable data-warehouse pipeline by **Mahesh Babu Pallapolu** that ingests
e-commerce transaction data, cleanses it with explicit data-quality rules,
models it as a star schema, supports incremental (watermark + merge) loads,
and regenerates a KPI report on every run — replacing manual spreadsheet
reporting with an automated refresh.

> Resume context: this project demonstrates the sales-warehouse work
> described on my resume (SQL/Excel integration into a unified modeled
> dataset for KPI reporting, cleansing/validation rules, automated
> refresh/reporting). The "60% manual reporting reduction" figure on the
> resume refers to that workplace context; it is **not** a measured result
> of this demo repository.

## Dataset

Primary dataset: **Kaggle "E-Commerce Data" by carrie1**
(<https://www.kaggle.com/datasets/carrie1/ecommerce-data>), which republishes
the **UCI Online Retail** dataset (originally donated by Dr Daqing Chen,
London South Bank University; UCI Machine Learning Repository). As described
on Kaggle/UCI, the file (`data.csv`, ~45 MB) contains **541,909 transaction
lines from Dec 2010 to Dec 2011** for a UK-based online retailer, with
columns `InvoiceNo, StockCode, Description, Quantity, InvoiceDate,
UnitPrice (GBP), CustomerID, Country`. Those are dataset-description facts,
not outputs measured by this repo.

The dataset is **not committed or redistributed here** (its Kaggle licence
is not stated on the dataset page). Download it with your own Kaggle
credentials:

```bash
# one-time: put your Kaggle API token at ~/.kaggle/kaggle.json (chmod 600)
pip install kaggle            # or: pip install kagglehub
kaggle datasets download -d carrie1/ecommerce-data -p data/raw --unzip
# or use the helper (checks credentials first, never reads the token):
python3 scripts/download_data.py
```

### Fixture vs. full dataset — read this before quoting numbers

No Kaggle credentials were available in the environment where this repo was
built and tested, so the demo/test runs use a small **schema-identical
fixture** (`src/fixture_data.py`, seeded) that reproduces the real file's
known quirks: `C`-prefixed cancellations with negative quantities, ~25%
missing `CustomerID`, zero/negative prices, exact duplicate lines, and
non-product StockCodes (`POST`, `DOT`, `M`). **All sample outputs below are
fixture numbers.** Run against the downloaded `data.csv` to get
full-dataset results; the report header always records which source a run
used.

## Architecture

```mermaid
flowchart LR
    A[Kaggle data.csv<br/>or .xlsx export<br/>or fixture] --> B[Staging<br/>stg_ecommerce_transactions<br/>verbatim per run]
    B --> C[Cleansed modeled extracts<br/>customers / products / sales]
    C --> D{Data-quality rules}
    D -->|fail| Q[quarantine_rejects<br/>reason + payload]
    D -->|pass| E[Star schema<br/>fact_sales + dimensions]
    E --> F[KPI SQL<br/>sql/03_kpi_queries.sql]
    F --> G[Automated report<br/>output/reports/kpi_report.md + CSVs]
    E --> H[audit_run_log + etl_watermark]
```

The customer/product/sales "extracts" are **modeled from the single Kaggle
file** — this repo does not invent separate CRM/ERP source systems.

## Data model

| Table | Type | Grain / notes |
|---|---|---|
| `fact_sales` | fact | one row per transaction line; cancellations negative, `is_cancellation=1`; merge key = hashed line key |
| `dim_customer` | dimension, **SCD Type 2** | versioned on country change (`effective_from/to`, `is_current`); missing `CustomerID` → `UNKNOWN` member so revenue is retained |
| `dim_product` | dimension, SCD Type 1 | `StockCode`, latest description wins |
| `dim_country` | dimension | transaction country |
| `dim_date` | dimension | calendar 2010–2012, `yyyymmdd` key |
| `stg_ecommerce_transactions` | staging | verbatim source rows per `run_id` |
| `cleansed_*` | cleansed | typed/normalised modeled extracts |
| `quarantine_rejects` | control | DQ failures with reason + JSON payload (deduplicated) |
| `audit_run_log`, `etl_watermark` | control | per-run status/counts; max `InvoiceDate` loaded |

Surrogate keys are integer autoincrements; facts resolve the customer
version effective on the invoice date.

## Quickstart

Requires Python 3.12 with `pandas`/`numpy` (see `requirements.txt`).
Excel (`.xlsx`) input additionally needs `openpyxl` — it is installed in
the build environment (3.1.2) and listed as optional; without it, export
the sheet to CSV (see `data/sample/excel_source_equivalent.csv` for the
expected shape). SQLite is stdlib; no server needed.

```bash
# Fixture demo (no Kaggle account needed)
python3 run_pipeline.py --mode full
python3 run_pipeline.py --mode incremental   # Jul–Dec 2011 fixture + late rows
python3 run_pipeline.py --mode incremental   # rerun: idempotent, 0 new rows

# Real Kaggle file (after download above)
python3 run_pipeline.py --mode full --input data/raw/data.csv
# ...or demonstrate incremental loading split by InvoiceDate:
python3 run_pipeline.py --mode full --input data/raw/data.csv --split-date 2011-06-30
python3 run_pipeline.py --mode incremental --input data/raw/data.csv --split-date 2011-06-30

python3 -m unittest discover -s tests -v
```

Outputs (gitignored): `output/warehouse.db`,
`output/reports/kpi_report.md` and `output/reports/kpi_*.csv`.
Scheduling examples (cron / Task Scheduler): `docs/scheduling.md`.
Column-level detail: `docs/data_dictionary.md`.

## Incremental logic

- Each run records a watermark = max `InvoiceDate` loaded.
- Fact rows merge on a hash of the full transaction line, so rerunning a
  batch loads 0 new rows and late-arriving rows (old `InvoiceDate` arriving
  in a later batch) insert exactly once.
- Rows are processed chronologically so SCD Type 2 customer versions open
  in date order; facts attach to the version effective on their date.
- `--mode full` rebuilds the warehouse from scratch.

## Data-quality rules (failures → `quarantine_rejects`)

| Rule | Handling |
|---|---|
| Cancellation invoice (`C` prefix) + negative quantity | loaded as return line, negative amount |
| Missing `CustomerID` | loaded against `UNKNOWN` customer; counted in KPIs |
| Negative quantity without `C` prefix, or `C` invoice with positive quantity | quarantine |
| Zero/negative `UnitPrice` | quarantine |
| Non-product StockCode (`POST`, `DOT`, `M`, `BANK CHARGES`, …) | quarantine |
| Unparseable `InvoiceDate`, missing invoice/stock code | quarantine |
| Exact duplicate line within a batch | quarantine (first copy loads) |

## KPI definitions (GBP, `sql/03_kpi_queries.sql`)

Net revenue (orders + cancellations), gross revenue (orders only), orders
(distinct non-cancellation invoices), average order value (gross revenue ÷
orders), cancellation rate (cancellation lines ÷ order lines),
missing-customer share, monthly revenue with MoM/YoY change, top products,
revenue by country with share %, top customers, and a DQ reject summary.

## Sample output (fixture run — not the Kaggle file)

```
full:        read 440, loaded 432, quarantined 8, cancellations 12,
             missing-customer lines 112
incremental: read 329, loaded 321, quarantined 8  -> fact_rows 753,
             order_lines 732, cancellation_lines 21,
             net_revenue_gbp 212,190.62, gross_revenue_gbp 219,285.13,
             customers_current 62 (incl. UNKNOWN), customer_versions 63
             (one SCD2 country change), products 30, countries 4,
             quarantined_total 16, watermark 2011-12-09 14:38
rerun:       loaded 0, merged_existing 321, totals unchanged (idempotent)
```

## Swapping in real sources

- **Another file with the same schema:** pass `--input` (CSV or `.xlsx`).
- **A different schema:** adapt the column mapping and rules in
  `src/warehouse.py` / `src/cleaning.py`; staging and star schema stay.
- **Snowflake (future/optional, not implemented):**
  `sql/04_snowflake_example.sql` sketches the equivalent `MERGE`; landing
  would use a stage + `COPY INTO`. No Snowflake account is used by this demo.
- **Power BI:** point it at `output/warehouse.db` (or the KPI CSVs) — the
  star schema is dashboard-ready; no `.pbix` is committed.

## Limitations

- SQLite, single-node, row-by-row merge: fine for ~0.5M lines, not a
  distributed warehouse. No orchestration (Airflow etc.) — scheduling is
  cron/Task Scheduler examples only.
- The line-hash merge key treats an exact duplicate transaction line as a
  duplicate; in the real file a small number of identical lines may be
  legitimate repeat purchases, which this design quarantines instead.
- Customer history is limited to country (the only customer attribute in
  the source); product descriptions use latest-wins (SCD1).
- Fixture results demonstrate mechanics only; full-dataset KPIs require
  downloading the Kaggle file with your own credentials.

## Licence

Code: MIT (see `LICENSE`). Dataset: not included; see Kaggle/UCI terms.
