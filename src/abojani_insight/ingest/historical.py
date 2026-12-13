from __future__ import annotations

"""Declarative historical-data loader.

Each source file is described by a :class:`SourceDescriptor` (pure data: where it
is, which columns hold the date/value, how the date is encoded, and the constant
identity to stamp on every row). One generic engine, :func:`load_descriptor`,
runs the identical pipeline for every file:

    read -> normalize headers -> locate columns by name -> coerce date & numbers
    -> inject constants -> hand to the existing domain parser -> existing ingest

Adding a new file later means adding a descriptor (and, for a new format, a
reader in :mod:`abojani_insight.readers`). Existing code is never replaced.
"""

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from abojani_insight.cleaning import coerce_float, coerce_iso_date
from abojani_insight.ingest.equities import ingest_equities, parse_equities_csv
from abojani_insight.ingest.fx import ingest_fx_rates, parse_fx_csv
from abojani_insight.ingest.indices import ingest_indices, parse_indices_df
from abojani_insight.ingest.policy_rates import ingest_policy_rates, parse_policy_rates_df
from abojani_insight.readers import read_table
from abojani_insight.utils_csv import normalize_columns

DATA_ROOT = Path("data/Financial_Modelling_Datasets")


@dataclass(frozen=True)
class SourceDescriptor:
    path: str  # relative to DATA_ROOT
    domain: str  # fx | equity | index | policy
    date_col: str  # source header (matched exact-first, then as a substring)
    date_kind: str  # excel_serial | ddmmyyyy | isodate | year | auto
    value_col: str  # source header for the rate/price/value column
    volume_col: str | None = None
    # injected constant identity (which ones apply depends on domain):
    pair: str | None = None
    ticker: str | None = None
    index_code: str | None = None
    series: str | None = None
    source: str | None = None
    unit: str | None = None


@dataclass
class LoadResult:
    path: str
    domain: str
    rows_in: int = 0
    loaded: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


def load_descriptor(descriptor: SourceDescriptor, data_root: Path = DATA_ROOT) -> LoadResult:
    result = LoadResult(path=descriptor.path, domain=descriptor.domain)
    try:
        raw = normalize_columns(read_table(data_root / descriptor.path))
        result.rows_in = len(raw)

        date_src = _find_column(raw, descriptor.date_col)
        value_src = _find_column(raw, descriptor.value_col)

        clean = pd.DataFrame()
        clean["date"] = raw[date_src].map(lambda v: coerce_iso_date(v, descriptor.date_kind))
        clean["__value"] = raw[value_src].map(coerce_float)
        if descriptor.volume_col:
            vol_src = _find_column(raw, descriptor.volume_col, required=False)
            if vol_src is not None:
                clean["__volume"] = raw[vol_src].map(coerce_float)

        valid = clean.dropna(subset=["date", "__value"]).reset_index(drop=True)
        result.skipped = result.rows_in - len(valid)

        result.loaded = _dispatch_ingest(descriptor, valid)
    except Exception as exc:  # per-file isolation: never abort the whole run
        result.errors.append(f"{type(exc).__name__}: {exc}")
    return result


def load_all(
    descriptors: list[SourceDescriptor] | None = None, data_root: Path = DATA_ROOT
) -> list[LoadResult]:
    return [load_descriptor(d, data_root) for d in (descriptors or DESCRIPTORS)]


# --- internals ---------------------------------------------------------------


def _find_column(df: pd.DataFrame, needle: str, required: bool = True) -> str | None:
    """Resolve a source column: exact (normalized) match first, else unique substring."""
    key = needle.strip().lower()
    cols = list(df.columns)
    if key in cols:
        return key
    matches = [c for c in cols if key in c]
    if len(matches) == 1:
        return matches[0]
    if not required and not matches:
        return None
    raise ValueError(
        f"column {needle!r} resolved to {matches!r} among {cols!r} (need exactly one)"
    )


def _dispatch_ingest(descriptor: SourceDescriptor, valid: pd.DataFrame) -> int:
    domain = descriptor.domain
    if domain == "fx":
        frame = pd.DataFrame(
            {"pair": descriptor.pair, "date": valid["date"], "rate": valid["__value"]}
        )
        return ingest_fx_rates(parse_fx_csv(frame, descriptor.source))

    if domain == "equity":
        frame = pd.DataFrame(
            {
                "ticker": descriptor.ticker,
                "date": valid["date"],
                "close": valid["__value"],
                "adj_vwap": valid["__value"],
                "volume": valid["__volume"] if "__volume" in valid.columns else None,
            }
        )
        return ingest_equities(parse_equities_csv(frame, descriptor.source))

    if domain == "index":
        frame = pd.DataFrame(
            {"index_code": descriptor.index_code, "date": valid["date"], "value": valid["__value"]}
        )
        return ingest_indices(parse_indices_df(frame, descriptor.source))

    if domain == "policy":
        frame = pd.DataFrame({"date": valid["date"], "value": valid["__value"]})
        records = parse_policy_rates_df(
            frame, descriptor.source or "", descriptor.series or "", descriptor.unit
        )
        return ingest_policy_rates(records)

    raise ValueError(f"unknown domain {domain!r}")


# --- descriptor catalogue -----------------------------------------------------

_FX = [
    ("Currencies/USD_KES_from_2016.xlsx", "USDKES"),
    ("Currencies/EUR_KES_from_2016.xlsx", "EURKES"),  # EUR_..(1).xlsx is a dup; excluded
    ("Currencies/GBP_KES_from_2016.xlsx", "GBPKES"),
    ("Currencies/JPY_KES_from_2016.xlsx", "JPYKES"),
]

_EQUITIES = [
    ("NSE_Listed_stocks_Data/Absa Share Price since 2007.xlsx", "ABSA"),
    ("NSE_Listed_stocks_Data/BAT Share Price since 2007.xlsx", "BAT"),
    ("NSE_Listed_stocks_Data/BK Share Price since 2018.xlsx", "BKG"),
    ("NSE_Listed_stocks_Data/BOC Share Price since 2009.xlsx", "BOC"),
    ("NSE_Listed_stocks_Data/Britam Share Price since 2011.xlsx", "BRIT"),
    ("NSE_Listed_stocks_Data/Carbacid Share Price since 2009.xlsx", "CARB"),
    ("NSE_Listed_stocks_Data/DTB Share Price since 2007.xlsx", "DTK"),
    ("NSE_Listed_stocks_Data/EABL Share Price since 2007.xlsx", "EABL"),
    ("NSE_Listed_stocks_Data/Equity Group Share Price since 2007.xlsx", "EQTY"),
    ("NSE_Listed_stocks_Data/Jubilee Share Price since 2006.xlsx", "JUB"),
    ("NSE_Listed_stocks_Data/KCB Group Share Price since 2007.xlsx", "KCB"),
    ("NSE_Listed_stocks_Data/Kakuzi Share Price since 2007.xlsx", "KUKZ"),
    ("NSE_Listed_stocks_Data/Kapchorua Tea Share Price since 2007.xlsx", "KAPC"),
    ("NSE_Listed_stocks_Data/KenGen Share Price since 2007.xlsx", "KEGN"),
    ("NSE_Listed_stocks_Data/Safaricom Share Price since 2008.xlsx", "SCOM"),
    ("NSE_Listed_stocks_Data/Standard Chartered Share Price since 2006.xlsx", "SCBK"),
    ("NSE_Listed_stocks_Data/Total Energies Share Price since 2007.xlsx", "TOTL"),
    ("NSE_Listed_stocks_Data/Williamson Tea Share Price since 2007.xlsx", "WTK"),
]

_INDICES = [
    ("NSE_Listed_stocks_Data/NSE 20 Share Index Since 2001.xlsx", "NSE20", "adjusted vwap"),
    ("NSE_Listed_stocks_Data/NSE ALL Share Index since 2008.xlsx", "NASI", "points"),
]

_POLICY = [
    # (path, series, date_col, date_kind, value_col, source, unit)
    ("Policy & Macro Events (Kenya)/Central Bank Rate (CBR)_from_2008.xlsx",
     "KE_CBR", "date", "ddmmyyyy", "central bank rate", "cbk", "percent"),
    ("Policy & Macro Events (Kenya)/CBK_Discount Window_from_2011.xlsx",
     "KE_CBK_DISCOUNT", "date", "ddmmyyyy", "discount window", "cbk", "percent"),
    ("Policy & Macro Events (Kenya)/91 day t bill_from_1997.xlsx",
     "KE_TBILL_91D", "issue date", "isodate", "average rate", "cbk", "percent"),
    ("Policy & Macro Events (Kenya)/182 day t bill_from_2002.xlsx",
     "KE_TBILL_182D", "issue date", "isodate", "average rate", "cbk", "percent"),
    ("Policy & Macro Events (Kenya)/364 day t bill_from-2009.xlsx",
     "KE_TBILL_364D", "issue date", "isodate", "average rate", "cbk", "percent"),
    ("Policy & Macro Events (Kenya)/Kenya Inflation Rate_from_2005_from_2010.xlsx",
     "KE_INFLATION_MONTHLY", "month", "excel_serial", "inflation", "knbs", "percent"),
    ("Policy & Macro Events (Kenya)/Kenya Annual inflation-from_2010.xlsx",
     "KE_INFLATION_ANNUAL", "year", "year", "inflation", "knbs", "percent"),
    ("Policy & Macro Events (Kenya)/Kenya Real GDP Growth_from-2015.xlsx",
     "KE_GDP_REAL_GROWTH", "year", "year", "gdp", "knbs", "percent"),
    ("Policy & Macro Events (Kenya)/Kenya_Nominal_GDP_from_2000.xlsx",
     "KE_GDP_NOMINAL_KSH", "year", "year", "gdp", "knbs", "ksh_million"),
]


def _build_descriptors() -> list[SourceDescriptor]:
    out: list[SourceDescriptor] = []
    for path, pair in _FX:
        out.append(SourceDescriptor(path, "fx", "date", "excel_mixed", "kes",
                                    pair=pair, source="historical"))
    for path, ticker in _EQUITIES:
        out.append(SourceDescriptor(path, "equity", "date", "excel_serial", "adjusted vwap",
                                    volume_col="volume", ticker=ticker, source="nse_adj_vwap"))
    for path, code, value_col in _INDICES:
        out.append(SourceDescriptor(path, "index", "date", "excel_serial", value_col,
                                    index_code=code, source="nse"))
    for path, series, date_col, date_kind, value_col, source, unit in _POLICY:
        out.append(SourceDescriptor(path, "policy", date_col, date_kind, value_col,
                                    series=series, source=source, unit=unit))
    return out


DESCRIPTORS: list[SourceDescriptor] = _build_descriptors()
