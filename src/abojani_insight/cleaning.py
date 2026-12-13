from __future__ import annotations

"""Reusable value-coercion helpers for data ingestion.

These functions are deliberately dependency-light and format-explicit: date
parsing never *sniffs* the format (that silently corrupts data — e.g. dd/mm vs
mm/dd, or a bare year that looks like an Excel serial). The caller declares the
`kind`, and each kind has exactly one interpretation.
"""

import math
from datetime import date, datetime

import pandas as pd

# Excel's day-zero for the modern 1900 date system. Using 1899-12-30 (not
# 1900-01-01) absorbs Excel's historical leap-year bug for the modern epoch.
_EXCEL_EPOCH = datetime(1899, 12, 30)

# A real Excel day serial for post-2000 data sits well above this; a bare
# calendar year sits well below it. The band keeps the two from ever colliding.
_SERIAL_MIN = 3000  # ~1908; comfortably above any 4-digit year we will see
_YEAR_MIN = 1900
_YEAR_MAX = 2100

# Tokens that mean "no value" in the source spreadsheets (e.g. "Did Not Trade").
_NULL_TOKENS = {"", "dnt", "n/a", "na", "-", "--", "nan", "none", "null"}

DateKind = str  # one of: excel_serial | ddmmyyyy | isodate | year | auto


def coerce_iso_date(value: object, kind: DateKind) -> str | None:
    """Return an ISO ``YYYY-MM-DD`` string, or ``None`` if the value is empty.

    `kind` is mandatory and dispatches the interpretation:
      - ``excel_serial`` : numeric day offset from 1899-12-30 (also accepts an
                            already-parsed datetime/Timestamp, which it passes through)
      - ``ddmmyyyy``     : text day-first ``DD/MM/YYYY`` (or ``DD-MM-YYYY``)
      - ``isodate``      : text ``YYYY-MM-DD``
      - ``year``         : a bare calendar year -> ``YYYY-01-01``
      - ``auto``         : only accepts an already-typed datetime/Timestamp
    """
    if _is_blank(value):
        return None

    # A spreadsheet reader may have already typed a cell as a date regardless of
    # the declared kind — always honour that.
    if isinstance(value, (datetime, date)):
        return value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, pd.Timestamp):
        return value.date().isoformat()

    if kind == "excel_serial":
        return _from_excel_serial(value)
    if kind == "excel_mixed":
        # A column that mixes serial-stored and text-stored dates (seen in the
        # currency files). Typed dates are already handled above; numbers are
        # serials; text is day-first / ISO.
        if isinstance(value, (int, float)):
            return _from_excel_serial(value)
        return _from_text(value, ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"))
    if kind == "ddmmyyyy":
        return _from_text(value, ("%d/%m/%Y", "%d-%m-%Y"))
    if kind == "isodate":
        return _from_text(value, ("%Y-%m-%d",))
    if kind == "year":
        return _from_year(value)
    if kind == "auto":
        raise ValueError(f"coerce_iso_date: 'auto' cannot parse raw value {value!r}")
    raise ValueError(f"coerce_iso_date: unknown date kind {kind!r}")


def coerce_float(value: object) -> float | None:
    """Return a float, or ``None`` for blank/sentinel cells.

    Handles thousands separators (``"967,838"`` -> ``967838.0``) and decimal
    commas (``"72,00"`` -> ``72.0``). A comma is read as a thousands separator
    only when it groups digits in threes; otherwise it is read as a decimal
    comma, per the agreed convention for this dataset.
    """
    if _is_blank(value):
        return None
    if isinstance(value, bool):  # guard: bool is a subclass of int
        return float(value)
    if isinstance(value, (int, float)):
        return None if (isinstance(value, float) and math.isnan(value)) else float(value)

    text = str(value).strip()
    if text.lower() in _NULL_TOKENS:
        return None

    normalized = _normalize_number_text(text)
    try:
        return float(normalized)
    except (TypeError, ValueError):
        return None


# --- internals ---------------------------------------------------------------


def _is_blank(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, str) and value.strip().lower() in _NULL_TOKENS:
        return True
    return False


def _from_excel_serial(value: object) -> str | None:
    try:
        serial = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ValueError(f"excel_serial expected a number, got {value!r}")
    if math.isnan(serial):
        return None
    if serial < _SERIAL_MIN:
        raise ValueError(
            f"excel_serial value {serial!r} is below the plausible band "
            f"(>= {_SERIAL_MIN}); likely mislabeled date_kind"
        )
    return (_EXCEL_EPOCH + pd.to_timedelta(serial, unit="D")).date().isoformat()


def _from_text(value: object, formats: tuple[str, ...]) -> str | None:
    text = str(value).strip()
    if not text:
        return None
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"date {text!r} did not match any of {formats}")


def _from_year(value: object) -> str | None:
    text = str(value).strip()
    # Tolerate "2016", "2016.0", "2016(*)" (projection markers seen in the data).
    digits = "".join(ch for ch in text if ch.isdigit())[:4]
    if not digits:
        return None
    year = int(digits)
    if not (_YEAR_MIN <= year <= _YEAR_MAX):
        raise ValueError(f"year {year!r} outside plausible range [{_YEAR_MIN}, {_YEAR_MAX}]")
    return f"{year:04d}-01-01"


def _normalize_number_text(text: str) -> str:
    text = text.replace(" ", "")
    if "," not in text:
        return text
    if "." in text:
        # Mixed separators: treat comma as thousands (e.g. "1,234.56").
        return text.replace(",", "")
    # Only commas present. A trailing group of exactly three digits means the
    # comma is a thousands separator ("967,838"); anything else is a decimal
    # comma ("72,00" -> "72.00").
    last_group = text.rsplit(",", 1)[-1]
    if len(last_group) == 3 and last_group.isdigit():
        return text.replace(",", "")
    return text.replace(",", ".")
