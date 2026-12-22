"""Warehouse load for Kaggle E-Commerce Data (UCI Online Retail).

staging (verbatim) -> cleansed modeled extracts -> star schema in SQLite.
Cancellations (C-prefixed InvoiceNo, negative quantity) load as return
lines with negative amounts. Missing CustomerID maps to an UNKNOWN
customer member so revenue is retained. Invalid rows (zero/negative price,
negative quantity without a cancellation prefix, non-product StockCodes,
unparseable dates, exact duplicates within a batch) are quarantined with a
reason. Fact rows merge on a hashed line key, so incremental reruns and
late-arriving rows are idempotent; the watermark records the max
InvoiceDate loaded per source.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from .cleaning import (NON_PRODUCT_CODES, is_cancellation, norm_customer_id,
                       norm_text, parse_invoice_datetime)

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent.parent
SOURCE = "kaggle_ecommerce_data"
UNKNOWN_CUSTOMER = "UNKNOWN"


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript((ROOT / "sql" / "01_ddl.sql").read_text(encoding="utf-8"))
    rows, d = [], date(2010, 1, 1)
    while d <= date(2012, 12, 31):
        rows.append((int(d.strftime("%Y%m%d")), d.isoformat(), d.year,
                     (d.month - 1) // 3 + 1, d.month, d.strftime("%B"), d.day,
                     d.strftime("%A"), int(d.weekday() >= 5), d.strftime("%Y-%m")))
        d += timedelta(days=1)
    conn.executemany("INSERT OR IGNORE INTO dim_date VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    if not conn.execute("SELECT 1 FROM dim_customer WHERE customer_id=?",
                        (UNKNOWN_CUSTOMER,)).fetchone():
        conn.execute(
            "INSERT INTO dim_customer(customer_id, country, effective_from,"
            " is_current, row_hash) VALUES (?, 'Unknown', '2010-01-01', 1, 'unknown')",
            (UNKNOWN_CUSTOMER,))
    conn.commit()


def read_source(path: Path) -> pd.DataFrame:
    """CSV primary; .xlsx supported via openpyxl when installed."""
    if path.suffix.lower() in {".xlsx", ".xls"}:
        try:
            return pd.read_excel(path, dtype=str, engine="openpyxl").fillna("")
        except ImportError as exc:
            raise RuntimeError(
                "Excel input needs openpyxl (pip install openpyxl); "
                "otherwise export the sheet to CSV and pass that file.") from exc
    # Kaggle data.csv is commonly latin-1 encoded.
    try:
        return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")
    except UnicodeDecodeError:
        return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="latin-1")


def _quarantine(conn, run_id, natural_key, reason, payload):
    payload_json = json.dumps(payload, default=str, sort_keys=True)
    conn.execute(
        "INSERT OR IGNORE INTO quarantine_rejects"
        "(run_id, source_name, natural_key, reason, payload_json, payload_hash)"
        " VALUES (?,?,?,?,?,?)",
        (run_id, SOURCE, natural_key, reason, payload_json,
         hashlib.sha256((reason + payload_json).encode()).hexdigest()))


def _customer_key(conn, customer_id: str, country: str, on_date: str) -> int:
    """SCD Type 2 on country: a changed country opens a new version."""
    if customer_id == UNKNOWN_CUSTOMER:
        return conn.execute(
            "SELECT customer_key FROM dim_customer WHERE customer_id=? AND is_current=1",
            (UNKNOWN_CUSTOMER,)).fetchone()[0]
    h = hashlib.sha256(f"{customer_id}|{country}".encode()).hexdigest()
    current = conn.execute(
        "SELECT customer_key, row_hash, effective_from FROM dim_customer"
        " WHERE customer_id=? AND is_current=1", (customer_id,)).fetchone()
    if current and current["row_hash"] == h:
        # Fact may predate this version (late arrival): prefer as-of version.
        asof = conn.execute(
            "SELECT customer_key FROM dim_customer WHERE customer_id=?"
            " AND effective_from<=? AND (effective_to IS NULL OR effective_to>=?)"
            " ORDER BY effective_from DESC LIMIT 1",
            (customer_id, on_date, on_date)).fetchone()
        return asof[0] if asof else current["customer_key"]
    if current and on_date >= current["effective_from"]:
        conn.execute(
            "UPDATE dim_customer SET effective_to=?, is_current=0 WHERE customer_key=?",
            ((date.fromisoformat(on_date) - timedelta(days=1)).isoformat(),
             current["customer_key"]))
        cur = conn.execute(
            "INSERT INTO dim_customer(customer_id, country, effective_from,"
            " is_current, row_hash) VALUES (?,?,?,1,?)",
            (customer_id, country, on_date, h))
        return cur.lastrowid
    if current:  # late row from before current version: attach to earliest
        return conn.execute(
            "SELECT customer_key FROM dim_customer WHERE customer_id=?"
            " ORDER BY effective_from LIMIT 1", (customer_id,)).fetchone()[0]
    cur = conn.execute(
        "INSERT INTO dim_customer(customer_id, country, effective_from,"
        " is_current, row_hash) VALUES (?,?,?,1,?)",
        (customer_id, country, on_date, h))
    return cur.lastrowid


def run_load(conn, mode: str, df: pd.DataFrame, source_label: str) -> dict:
    cur = conn.execute(
        "INSERT INTO audit_run_log(mode, source_label, status) VALUES (?,?, 'running')",
        (mode, source_label))
    run_id = cur.lastrowid
    conn.commit()
    stats = {"read": len(df), "loaded": 0, "merged_existing": 0, "quarantined": 0,
             "cancellations": 0, "missing_customer": 0}
    try:
        cols = ["InvoiceNo", "StockCode", "Description", "Quantity",
                "InvoiceDate", "UnitPrice", "CustomerID", "Country"]
        missing = [c for c in cols if c not in df.columns]
        if missing:
            raise ValueError(f"input is missing expected Kaggle columns: {missing}")
        for _, row in df.iterrows():
            conn.execute(
                f"INSERT INTO stg_ecommerce_transactions(run_id,{','.join(cols)})"
                f" VALUES ({','.join('?' * 9)})",
                [run_id, *[str(row.get(c, "")) for c in cols]])

        seen: set[str] = set()
        max_invoice_dt = ""
        # Process chronologically so SCD Type 2 versions open in date order.
        df = df.assign(_sort_dt=df["InvoiceDate"].map(
            lambda v: parse_invoice_datetime(v) or "9999")).sort_values("_sort_dt")
        for _, row in df.iterrows():
            invoice = norm_text(row.get("InvoiceNo"))
            stock = norm_text(row.get("StockCode"))
            desc = norm_text(row.get("Description"))
            country = norm_text(row.get("Country")) or "Unknown"
            customer_id = norm_customer_id(row.get("CustomerID"))
            when = parse_invoice_datetime(row.get("InvoiceDate"))
            try:
                qty = int(float(row.get("Quantity")))
            except (TypeError, ValueError):
                qty = None
            try:
                price = float(row.get("UnitPrice"))
            except (TypeError, ValueError):
                price = None
            cancel = is_cancellation(invoice)

            reason = None
            if not invoice or not stock:
                reason = "missing InvoiceNo or StockCode"
            elif stock in NON_PRODUCT_CODES:
                reason = "non-product StockCode"
            elif when is None:
                reason = "unparseable InvoiceDate"
            elif qty is None or qty == 0:
                reason = "missing or zero Quantity"
            elif qty < 0 and not cancel:
                reason = "negative Quantity without cancellation invoice"
            elif qty > 0 and cancel:
                reason = "cancellation invoice with positive Quantity"
            elif price is None or price <= 0:
                reason = "zero or negative UnitPrice"
            line_key = hashlib.sha256("|".join(
                str(x) for x in (invoice, stock, desc, qty, when, price,
                                 customer_id, country)).encode()).hexdigest()
            if reason is None and line_key in seen:
                reason = "exact duplicate line within batch"
            seen.add(line_key)
            if reason:
                _quarantine(conn, run_id, invoice, reason, dict(row))
                stats["quarantined"] += 1
                continue

            max_invoice_dt = max(max_invoice_dt, when)
            if customer_id is None:
                stats["missing_customer"] += 1
                customer_id = UNKNOWN_CUSTOMER
            if cancel:
                stats["cancellations"] += 1
            on_date = when[:10]
            conn.execute("INSERT OR REPLACE INTO cleansed_customers VALUES (?,?)",
                         (customer_id, country))
            conn.execute("INSERT OR REPLACE INTO cleansed_products VALUES (?,?)",
                         (stock, desc))
            amount = round(qty * price, 2)
            conn.execute(
                "INSERT OR REPLACE INTO cleansed_sales VALUES (?,?,?,?,?,?,?,?,?,?)",
                (line_key, invoice, stock, customer_id, country, when, qty,
                 price, amount, int(cancel)))
            if conn.execute("SELECT 1 FROM fact_sales WHERE line_key=?",
                            (line_key,)).fetchone():
                # Already merged (rerun / late duplicate): true no-op, so
                # dimensions and facts stay byte-stable across reruns.
                stats["merged_existing"] += 1
                continue
            conn.execute(
                "INSERT INTO dim_product(stock_code, description) VALUES (?,?)"
                " ON CONFLICT(stock_code) DO UPDATE SET"
                " description=COALESCE(excluded.description, dim_product.description)",
                (stock, desc))
            product_key = conn.execute(
                "SELECT product_key FROM dim_product WHERE stock_code=?",
                (stock,)).fetchone()[0]
            conn.execute("INSERT OR IGNORE INTO dim_country(country) VALUES (?)",
                         (country,))
            country_key = conn.execute(
                "SELECT country_key FROM dim_country WHERE country=?",
                (country,)).fetchone()[0]
            conn.execute(
                "INSERT INTO fact_sales(line_key, invoice_no, date_key, customer_key,"
                " product_key, country_key, quantity, unit_price, line_amount,"
                " is_cancellation, invoice_datetime) VALUES (?,?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(line_key) DO UPDATE SET line_amount=excluded.line_amount,"
                " quantity=excluded.quantity, unit_price=excluded.unit_price",
                (line_key, invoice, int(on_date.replace("-", "")),
                 _customer_key(conn, customer_id, country, on_date),
                 product_key, country_key, qty, price, amount, int(cancel), when))
            stats["loaded"] += 1

        if max_invoice_dt:
            prev = conn.execute(
                "SELECT watermark_value FROM etl_watermark WHERE source_name=?",
                (SOURCE,)).fetchone()
            wm = max(max_invoice_dt, prev[0] if prev else "")
            conn.execute(
                "INSERT INTO etl_watermark VALUES (?,?) ON CONFLICT(source_name)"
                " DO UPDATE SET watermark_value=excluded.watermark_value",
                (SOURCE, wm))
        conn.executescript(
            (ROOT / "sql" / "02_transformations.sql").read_text(encoding="utf-8"))
        recon = reconcile(conn)
        conn.execute(
            "UPDATE audit_run_log SET status='success', finished_at=datetime('now'),"
            " rows_read=?, rows_loaded=?, rows_quarantined=?, details_json=?"
            " WHERE run_id=?",
            (stats["read"], stats["loaded"], stats["quarantined"],
             json.dumps({"stats": stats, "reconciliation": recon}), run_id))
        conn.commit()
        log.info("run %s (%s, %s): %s", run_id, mode, source_label, stats)
        return {"run_id": run_id, "mode": mode, "source_label": source_label,
                "stats": stats, "reconciliation": recon}
    except Exception as exc:
        conn.rollback()
        conn.execute(
            "UPDATE audit_run_log SET status='failed', finished_at=datetime('now'),"
            " details_json=? WHERE run_id=?",
            (json.dumps({"error": str(exc)}), run_id))
        conn.commit()
        raise


def reconcile(conn) -> dict:
    q = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
    return {
        "fact_rows": q("SELECT COUNT(*) FROM fact_sales"),
        "order_lines": q("SELECT COUNT(*) FROM fact_sales WHERE is_cancellation=0"),
        "cancellation_lines": q("SELECT COUNT(*) FROM fact_sales WHERE is_cancellation=1"),
        "net_revenue_gbp": round(q("SELECT COALESCE(SUM(line_amount),0) FROM fact_sales"), 2),
        "gross_revenue_gbp": round(q("SELECT COALESCE(SUM(line_amount),0) FROM fact_sales"
                                     " WHERE is_cancellation=0"), 2),
        "customers_current": q("SELECT COUNT(*) FROM dim_customer WHERE is_current=1"),
        "customer_versions": q("SELECT COUNT(*) FROM dim_customer"),
        "products": q("SELECT COUNT(*) FROM dim_product"),
        "countries": q("SELECT COUNT(*) FROM dim_country"),
        "quarantined_total": q("SELECT COUNT(*) FROM quarantine_rejects"),
        "watermark_max_invoice_datetime": (conn.execute(
            "SELECT watermark_value FROM etl_watermark WHERE source_name=?",
            (SOURCE,)).fetchone() or [None])[0],
    }
