"""Parsing helpers for the Kaggle / UCI Online Retail schema."""
from __future__ import annotations

from datetime import datetime

# Non-product StockCodes present in the real dataset (postage, manual
# adjustments, bank charges, samples, etc.) — quarantined, never sold items.
NON_PRODUCT_CODES = {
    "POST", "DOT", "M", "BANK CHARGES", "PADS", "D", "S", "AMAZONFEE",
    "CRUK", "C2", "gift_0001_40", "gift_0001_30", "gift_0001_20",
    "gift_0001_10",
}
DATE_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%m/%d/%Y %H:%M",
                "%m/%d/%y %H:%M", "%d/%m/%Y %H:%M", "%Y-%m-%d", "%m/%d/%Y")


def parse_invoice_datetime(value) -> str | None:
    """Return 'yyyy-mm-dd hh:mm' for Kaggle/UCI InvoiceDate formats."""
    if value is None:
        return None
    s = str(value).strip()
    if not s or s.lower() in {"null", "none", "nan"}:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            continue
    return None


def norm_text(value) -> str | None:
    if value is None:
        return None
    s = " ".join(str(value).strip().split())
    return None if not s or s.lower() in {"nan", "none", "null"} else s


def norm_customer_id(value) -> str | None:
    """CustomerID arrives as 17850, '17850.0', or blank (~25% of real rows)."""
    s = norm_text(value)
    if s is None:
        return None
    if s.endswith(".0"):
        s = s[:-2]
    return s


def is_cancellation(invoice_no: str | None) -> bool:
    """Cancellations carry a 'C' prefix on InvoiceNo in this dataset."""
    return bool(invoice_no) and invoice_no.strip().upper().startswith("C")
