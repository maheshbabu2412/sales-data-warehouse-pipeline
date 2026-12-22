"""Automated KPI reporting: executes sql/03_kpi_queries.sql and writes a
Markdown report plus one CSV per KPI table on every pipeline run. The
report header records whether the run used the real Kaggle file or the
schema-identical fixture, so fixture numbers are never mistaken for
full-dataset results.
"""
from __future__ import annotations

import csv
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_kpi_queries() -> dict[str, str]:
    text = (ROOT / "sql" / "03_kpi_queries.sql").read_text(encoding="utf-8")
    parts = re.split(r"--\s*name:\s*(\w+)\s*\n", text)
    return {parts[i]: parts[i + 1].strip().rstrip(";")
            for i in range(1, len(parts) - 1, 2)}


def _md_table(headers, rows) -> str:
    def fmt(v):
        return "" if v is None else (f"{v:,.2f}" if isinstance(v, float) else str(v))
    lines = ["| " + " | ".join(headers) + " |",
             "| " + " | ".join("---" for _ in headers) + " |"]
    lines += ["| " + " | ".join(fmt(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def generate_report(conn: sqlite3.Connection, output_dir: Path,
                    run_result: dict) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    sections = [
        "# Sales KPI Report",
        "",
        f"_Generated automatically on every pipeline run. Last run: {stamp}._",
        f"_Source of this run: **{run_result['source_label']}** "
        f"(mode: {run_result['mode']}). Amounts in GBP._",
        "",
        "## Reconciliation",
        "",
        _md_table(["metric", "value"],
                  sorted(run_result["reconciliation"].items())),
        "",
    ]
    for name, sql in load_kpi_queries().items():
        cur = conn.execute(sql)
        headers = [d[0] for d in cur.description]
        rows = cur.fetchall()
        with open(output_dir / f"kpi_{name}.csv", "w", newline="",
                  encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(headers)
            writer.writerows(rows)
        sections += [f"## {name.replace('_', ' ').title()}", "",
                     _md_table(headers, rows), ""]
    report_path = output_dir / "kpi_report.md"
    report_path.write_text("\n".join(sections), encoding="utf-8")
    return report_path
