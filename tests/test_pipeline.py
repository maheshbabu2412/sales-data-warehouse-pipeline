"""Unit + integration tests (stdlib unittest; no pytest required).

All runs use the schema-identical fixture, never the Kaggle file.
Run:  python3 -m unittest discover -s tests -v
"""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.cleaning import (is_cancellation, norm_customer_id,  # noqa: E402
                          parse_invoice_datetime)
from run_pipeline import main  # noqa: E402


class TestCleaning(unittest.TestCase):
    def test_invoice_datetime_formats(self):
        self.assertEqual(parse_invoice_datetime("12/1/2010 8:26"), "2010-12-01 08:26")
        self.assertEqual(parse_invoice_datetime("2011-06-30 18:00"), "2011-06-30 18:00")
        self.assertIsNone(parse_invoice_datetime("bad-date"))

    def test_customer_id_and_cancellation(self):
        self.assertEqual(norm_customer_id("17850.0"), "17850")
        self.assertIsNone(norm_customer_id(""))
        self.assertTrue(is_cancellation("C536379"))
        self.assertFalse(is_cancellation("536365"))


class TestFixturePipeline(unittest.TestCase):
    def _run(self, tmp, mode):
        return main(["--mode", mode, "--db", str(Path(tmp) / "wh.db"),
                     "--data-dir", str(Path(tmp) / "raw"),
                     "--output-dir", str(Path(tmp) / "reports")])

    def _counts(self, tmp):
        conn = sqlite3.connect(Path(tmp) / "wh.db")
        q = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
        out = {
            "fact": q("SELECT COUNT(*) FROM fact_sales"),
            "cancellations": q("SELECT COUNT(*) FROM fact_sales WHERE is_cancellation=1"),
            "net": q("SELECT ROUND(SUM(line_amount),2) FROM fact_sales"),
            "quarantine": q("SELECT COUNT(*) FROM quarantine_rejects"),
            "unknown_customer_lines": q(
                "SELECT COUNT(*) FROM fact_sales f JOIN dim_customer c"
                " ON c.customer_key=f.customer_key WHERE c.customer_id='UNKNOWN'"),
            "audit_success": q("SELECT COUNT(*) FROM audit_run_log WHERE status='success'"),
        }
        conn.close()
        return out

    def test_full_incremental_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self._run(tmp, "full"), 0)
            full = self._counts(tmp)
            self.assertGreater(full["fact"], 400)
            self.assertGreater(full["cancellations"], 0)        # C-invoices as returns
            self.assertGreater(full["quarantine"], 0)           # real quirks caught
            self.assertGreater(full["unknown_customer_lines"], 0)  # missing CustomerID
            self.assertTrue((Path(tmp) / "reports" / "kpi_report.md").exists())

            self.assertEqual(self._run(tmp, "incremental"), 0)
            inc = self._counts(tmp)
            self.assertGreater(inc["fact"], full["fact"])       # Jul–Dec + late rows

            self.assertEqual(self._run(tmp, "incremental"), 0)  # idempotent rerun
            again = self._counts(tmp)
            self.assertEqual(again["fact"], inc["fact"])
            self.assertEqual(again["net"], inc["net"])
            self.assertEqual(again["quarantine"], inc["quarantine"])
            self.assertGreaterEqual(again["audit_success"], 3)


if __name__ == "__main__":
    unittest.main()
