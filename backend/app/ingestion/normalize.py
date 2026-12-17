"""Deterministic value normalization. Pure functions; no I/O. All money uses Decimal."""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CURRENCY_SYMBOLS = {"$": "USD", "US$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "¥": "JPY", "C$": "CAD", "A$": "AUD"}
ISO_CURRENCIES = {"USD", "EUR", "GBP", "INR", "JPY", "CAD", "AUD", "CHF", "SGD", "CNY", "SEK", "NOK", "DKK", "ZAR", "BRL", "MXN", "HKD", "NZD"}

def _scale_rx(words: str) -> re.Pattern:
    return re.compile(rf"(?<![A-Za-z])({words})(?![A-Za-z])", re.I)


SCALE_WORDS = [
    (_scale_rx("bn|billion|b"), Decimal("1000000000")),
    (_scale_rx("mm|mn|mio|million|m"), Decimal("1000000")),
    (_scale_rx("k|thousand|000s|'000"), Decimal("1000")),
    (_scale_rx("cr|crore"), Decimal("10000000")),
    (_scale_rx("lakh|lac"), Decimal("100000")),
]

CENT = Decimal("0.01")


def norm_text(s) -> str:
    """Lower-case, accent-folded, punctuation-collapsed text for matching."""
    if s is None:
        return ""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = s.lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9%$]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def is_blank(v) -> bool:
    return v is None or (isinstance(v, str) and v.strip() in ("", "-", "--", "n/a", "N/A", "NA", "#N/A", "null", "None"))


def scale_from_text(text: str | None) -> Decimal | None:
    """Detect unit scale from a header such as 'TCV (USD M)' or 'Amount $K'."""
    if not text:
        return None
    t = str(text)
    inner = " ".join(re.findall(r"[\(\[]([^\)\]]*)[\)\]]", t)) or t
    for rx, mult in SCALE_WORDS:
        if rx.search(inner):
            return mult
    return None


def currency_from_text(text: str | None) -> str | None:
    if not text:
        return None
    t = str(text)
    for sym in sorted(CURRENCY_SYMBOLS, key=len, reverse=True):
        if sym in t:
            return CURRENCY_SYMBOLS[sym]
    for tok in re.findall(r"[A-Za-z]{3}", t):
        if tok.upper() in ISO_CURRENCIES:
            return tok.upper()
    return None


def parse_currency(v) -> str | None:
    if is_blank(v):
        return None
    s = str(v).strip()
    if s.upper() in ISO_CURRENCIES:
        return s.upper()
    return currency_from_text(s)


def parse_amount(v, column_scale: Decimal | None = None) -> tuple[Decimal | None, str | None, str | None]:
    """Return (amount, currency_hint, error). Blank -> (None, None, None). Unparseable -> (None, None, reason)."""
    if is_blank(v):
        return None, None, None
    if isinstance(v, bool):
        return None, None, "boolean is not an amount"
    if isinstance(v, (int, float, Decimal)):
        try:
            d = Decimal(str(v))
        except InvalidOperation:
            return None, None, "invalid number"
        if column_scale:
            d *= column_scale
        return d.quantize(CENT, rounding=ROUND_HALF_UP), None, None
    s = str(v).strip()
    cur = currency_from_text(s)
    neg = s.startswith("(") and s.endswith(")") or s.startswith("-")
    scale = None
    for rx, mult in SCALE_WORDS:
        if rx.search(s.replace(",", "")):
            scale = mult
            break
    num = re.sub(r"[^0-9.,]", "", s)
    if not num or not re.search(r"\d", num):
        return None, cur, f"no numeric content in '{s[:40]}'"
    # handle thousands separators: "1,234,567.89" or "1.234.567,89"
    if num.count(",") and num.count(".") and num.rfind(",") > num.rfind("."):
        num = num.replace(".", "").replace(",", ".")
    else:
        num = num.replace(",", "")
    if num.count(".") > 1:
        return None, cur, f"ambiguous number '{s[:40]}'"
    try:
        d = Decimal(num)
    except InvalidOperation:
        return None, cur, f"invalid number '{s[:40]}'"
    if scale:
        d *= scale
    elif column_scale:
        d *= column_scale
    if neg:
        d = -d
    return d.quantize(CENT, rounding=ROUND_HALF_UP), cur, None


EXCEL_EPOCH = date(1899, 12, 30)
_DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%d-%b-%Y", "%d-%b-%y", "%b %d, %Y", "%d %b %Y", "%B %d, %Y",
                 "%Y/%m/%d", "%d.%m.%Y", "%b-%y", "%b %Y", "%Y-%m"]


def parse_date(v) -> tuple[date | None, str | None]:
    if is_blank(v):
        return None, None
    if isinstance(v, datetime):
        return v.date(), None
    if isinstance(v, date):
        return v, None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if 20000 < float(v) < 80000:  # plausible Excel serial (1954-2119)
            return EXCEL_EPOCH + timedelta(days=int(v)), None
        return None, f"number {v} is not a date"
    s = str(v).strip()
    s2 = re.sub(r"T.*$", "", s) if re.match(r"\d{4}-\d{2}-\d{2}T", s) else s
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s2, fmt).date(), None
        except ValueError:
            continue
    m = re.match(r"^(?:Q([1-4])\s*[-/ ]?\s*(?:FY)?\s*(\d{2,4}))$", s, re.I)
    if m:
        q, y = int(m.group(1)), int(m.group(2))
        y = y + 2000 if y < 100 else y
        return date(y, q * 3, 1), None
    return None, f"unrecognized date '{s[:40]}'"


CRM_ID_PATTERNS = [
    re.compile(r"\b(006[A-Za-z0-9]{12,15})\b"),              # Salesforce opportunity ids
    re.compile(r"\b([A-Z]{2,6}[-_ ]?\d{3,12})\b"),            # OPP-12345, CRM_000123, OPTY 991
    re.compile(r"^\s*(\d{4,15})\s*$"),                        # pure numeric
]


def extract_crm_id(v) -> str | None:
    if is_blank(v):
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    for rx in CRM_ID_PATTERNS:
        m = rx.search(s)
        if m:
            return re.sub(r"\s+", "-", m.group(1).upper()) if not m.group(1).startswith("006") else m.group(1)
    # fall back to the trimmed raw string if it looks like an identifier (no spaces, short)
    if len(s) <= 40 and " " not in s:
        return s.upper()
    return None


QUAL_TRUE = {"qualified", "yes", "y", "true", "1", "q", "qual"}
QUAL_FALSE = {"unqualified", "not qualified", "no", "n", "false", "0", "uq", "unqual", "non qualified", "nq"}


def parse_qualification(v) -> str | None:
    if is_blank(v):
        return None
    t = norm_text(v)
    if t in QUAL_FALSE or "unqualif" in t or "not qualif" in t or "non qualif" in t:
        return "unqualified"
    if t in QUAL_TRUE or "qualif" in t:
        return "qualified"
    return None


def parse_confidence(v) -> float | None:
    """Mapping confidence from a source column: 0-1, 0-100, or High/Medium/Low."""
    if is_blank(v):
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        f = float(v)
        return f / 100 if f > 1 else f
    t = norm_text(v)
    if t.endswith("%"):
        t = t[:-1]
    try:
        f = float(t)
        return f / 100 if f > 1 else f
    except ValueError:
        pass
    return {"high": 0.9, "h": 0.9, "medium": 0.6, "med": 0.6, "m": 0.6, "low": 0.3, "l": 0.3}.get(t)


def similarity(a: str, b: str) -> float:
    """Token-aware similarity in [0,1] combining Jaccard and sequence ratio."""
    from difflib import SequenceMatcher
    na, nb = norm_text(a), norm_text(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ta, tb = set(na.split()), set(nb.split())
    stop = {"and", "the", "of", "services", "service", "group", "unit", "bu"}
    ta2, tb2 = ta - stop or ta, tb - stop or tb
    jac = len(ta2 & tb2) / len(ta2 | tb2)
    seq = SequenceMatcher(None, na, nb).ratio()
    contain = 0.9 if (na in nb or nb in na) and min(len(na), len(nb)) >= 4 else 0.0
    return max(jac * 0.6 + seq * 0.4, contain * 0.95 if contain else 0.0, seq if seq > 0.92 else 0.0)
