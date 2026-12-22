#!/usr/bin/env python3
"""Sales Data Warehouse & Automated Reporting Pipeline.

Primary dataset: Kaggle "E-Commerce Data" by carrie1
(https://www.kaggle.com/datasets/carrie1/ecommerce-data), the UCI Online
Retail dataset. Download it with scripts/download_data.py (your own Kaggle
credentials), then:

    python3 run_pipeline.py --mode full --input data/raw/data.csv
    python3 run_pipeline.py --mode full --input data/raw/data.csv --split-date 2011-06-30
    python3 run_pipeline.py --mode incremental --input data/raw/data.csv --split-date 2011-06-30

With no --input, a small schema-identical FIXTURE (not Kaggle data) is
generated and loaded instead, split by InvoiceDate for the incremental
demo. Fixture results must not be presented as full-dataset results.

Every run stages -> cleanses -> loads the star schema, quarantines invalid
rows, writes an audit record, and regenerates the KPI report.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.cleaning import parse_invoice_datetime       # noqa: E402
from src.fixture_data import generate_fixture         # noqa: E402
from src.report import generate_report                # noqa: E402
from src.warehouse import connect, init_schema, read_source, run_load  # noqa: E402


def _load_batch(args, mode: str, conn) -> dict:
    if args.input:
        df = read_source(args.input)
        label = f"kaggle-file:{args.input.name}"
        if args.split_date:
            parsed = df["InvoiceDate"].map(
                lambda v: (parse_invoice_datetime(v) or "")[:10])
            df = df[parsed <= args.split_date] if mode == "full" \
                else df[parsed > args.split_date]
            label += f" ({mode} split at {args.split_date})"
    else:
        path = generate_fixture(mode, args.data_dir / "fixture", args.seed)
        df = read_source(path)
        label = f"FIXTURE (schema-identical demo, not Kaggle data): {path.name}"
    return run_load(conn, mode, df, label)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["full", "incremental"], default="full")
    parser.add_argument("--input", type=Path, default=None,
                        help="Kaggle data.csv (or .xlsx export); omit for fixture demo")
    parser.add_argument("--split-date", default=None,
                        help="yyyy-mm-dd; full loads <= date, incremental loads > date")
    parser.add_argument("--db", type=Path, default=ROOT / "output" / "warehouse.db")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output" / "reports")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("run_pipeline")

    if args.mode == "full" and args.db.exists():
        args.db.unlink()
        log.info("full mode: removed existing warehouse %s", args.db)
    conn = connect(args.db)
    init_schema(conn)
    if args.mode == "incremental" and not conn.execute(
            "SELECT 1 FROM fact_sales LIMIT 1").fetchone():
        log.warning("incremental requested on empty warehouse; running full first")
        print(json.dumps(_load_batch(args, "full", conn), indent=2))
    result = _load_batch(args, args.mode, conn)
    report = generate_report(conn, args.output_dir, result)
    conn.close()
    print(json.dumps(result, indent=2))
    print(f"KPI report written to {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
