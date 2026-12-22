"""Schema-identical FIXTURE for local testing — not Kaggle data.

No Kaggle credentials are available in CI/demo environments, so tests and
the default demo run use this small deterministic fixture. It mimics the
Kaggle "E-Commerce Data" (UCI Online Retail) schema and its real quirks:
C-prefixed cancellations with negative quantities, missing CustomerID,
zero/negative prices, exact duplicate lines, and non-product StockCodes
(POST, DOT, M). Fixture numbers must never be presented as results from
the full Kaggle file.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

COLUMNS = ["InvoiceNo", "StockCode", "Description", "Quantity",
           "InvoiceDate", "UnitPrice", "CustomerID", "Country"]
COUNTRIES = ["United Kingdom"] * 8 + ["Germany", "France", "Spain", "Netherlands"]
PRODUCTS = [(f"SKU{1000 + i}", f"FIXTURE PRODUCT {i}") for i in range(1, 31)]


def _rows(rng, count, start, end, first_invoice):
    rows = []
    span_minutes = int((end - start).total_seconds() // 60)
    for i in range(count):
        invoice = str(first_invoice + i // rng.randint(1, 4))
        stock, desc = rng.choice(PRODUCTS)
        when = start + timedelta(minutes=rng.randint(0, span_minutes))
        customer = rng.randint(12000, 12060)
        # A customer's country is stable (mostly UK, as in the real file);
        # one fixture customer changes country mid-2011 to exercise SCD2.
        if customer == 12001 and when >= datetime(2011, 7, 1):
            country = "France"
        elif customer % 10 == 0:
            country = COUNTRIES[8 + customer % 4]
        else:
            country = "United Kingdom"
        rows.append({
            "InvoiceNo": invoice, "StockCode": stock, "Description": desc,
            "Quantity": rng.randint(1, 24),
            "InvoiceDate": when.strftime("%m/%d/%Y %H:%M"),
            "UnitPrice": round(rng.uniform(0.85, 45.0), 2),
            # ~25% missing CustomerID, as in the real file
            "CustomerID": "" if rng.random() < 0.25 else str(customer),
            "Country": country,
        })
    return rows


def _inject_quirks(rows, rng):
    rows = list(rows)
    for i in range(0, len(rows), 37):  # cancellations: C prefix, negative qty
        c = dict(rows[i]); c["InvoiceNo"] = "C" + c["InvoiceNo"]
        c["Quantity"] = -abs(int(c["Quantity"])); rows.append(c)
    rows.append(dict(rows[3]))  # exact duplicate line
    bad = dict(rows[5]); bad["InvoiceNo"] = "999001"; bad["Quantity"] = -3
    rows.append(bad)  # negative qty without cancellation prefix
    bad = dict(rows[7]); bad["InvoiceNo"] = "999002"; bad["UnitPrice"] = 0
    rows.append(bad)  # zero price
    bad = dict(rows[9]); bad["InvoiceNo"] = "999003"; bad["UnitPrice"] = -2.5
    rows.append(bad)  # negative price
    for j, code in enumerate(["POST", "DOT", "M"]):  # non-product codes
        bad = dict(rows[11 + j]); bad["InvoiceNo"] = f"99901{j}"
        bad["StockCode"] = code; bad["Description"] = code; rows.append(bad)
    bad = dict(rows[13]); bad["InvoiceNo"] = "999020"; bad["InvoiceDate"] = "bad-date"
    rows.append(bad)
    return rows


def generate_fixture(batch: str, out_dir: Path, seed: int = 42) -> Path:
    """Write fixture batch split by InvoiceDate.

    'full' covers Dec 2010–Jun 2011; 'incremental' covers Jul–Dec 2011 plus
    a few late-arriving rows dated in the first window (they merge by
    natural key, so a rerun stays idempotent).
    """
    rng = random.Random(seed if batch == "full" else seed + 1)
    out_dir.mkdir(parents=True, exist_ok=True)
    if batch == "full":
        rows = _rows(rng, 420, datetime(2010, 12, 1, 8), datetime(2011, 6, 30, 18), 536365)
    else:
        rows = _rows(rng, 300, datetime(2011, 7, 1, 8), datetime(2011, 12, 9, 18), 570000)
        rows += _rows(rng, 12, datetime(2011, 5, 1, 8), datetime(2011, 6, 15, 18), 580000)
    df = pd.DataFrame(_inject_quirks(rows, rng), columns=COLUMNS)
    path = out_dir / f"fixture_ecommerce_{batch}.csv"
    df.to_csv(path, index=False)
    return path
