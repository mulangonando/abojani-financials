"""Fiscal half-year labelling for charts and tables.

The DB stores each half by its calendar ``period_end`` (ISO ``YYYY-MM-DD``), but
companies report on different fiscal calendars, so the same month means a
different half depending on the issuer:

* Safaricom (``sep``, FY ends 31 Mar): 30 Sep -> H1, 31 Mar -> H2.
* Banks/BAT (``jun``, FY ends 31 Dec): 30 Jun -> H1, 31 Dec -> H2.
* EABL (``dec``, FY ends 30 Jun): 31 Dec -> H1, 30 Jun -> H2.

The convention per ticker comes from the ingest specs (the single source of
truth), so this never drifts from how the data was loaded. The fiscal-year label
follows the user's convention — "H1 2022 ends Sep 2021", i.e. the half ending in
Sep 2021 is FY2022 H1.
"""

from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=1)
def _ticker_convention() -> dict[str, str]:
    """Map ticker -> fiscal convention (``sep`` / ``jun`` / ``dec``)."""
    from abojani_insight.ingest.statements import STATEMENTS

    return {spec.ticker: spec.period_convention for spec in STATEMENTS}


def _fy2(year: int) -> str:
    return f"{year % 100:02d}"


def half_year_label(ticker: str, period_end: str) -> str:
    """Human fiscal label for a ``period_end`` — e.g. ``"FY22 H1"``.

    Falls back to the raw ``period_end`` when the ticker's convention or the
    month is unrecognised, so a chart never shows a blank tick.
    """
    conv = _ticker_convention().get(ticker.upper())
    try:
        year = int(period_end[:4])
        month = int(period_end[5:7])
    except (ValueError, IndexError):
        return str(period_end)

    if conv == "sep":
        if month == 9:
            return f"FY{_fy2(year + 1)} H1"
        if month == 3:
            return f"FY{_fy2(year)} H2"
    elif conv == "jun":
        if month == 6:
            return f"FY{_fy2(year)} H1"
        if month == 12:
            return f"FY{_fy2(year)} H2"
    elif conv == "dec":
        if month == 12:
            return f"FY{_fy2(year + 1)} H1"
        if month == 6:
            return f"FY{_fy2(year)} H2"
    return str(period_end)


__all__ = ["half_year_label"]
