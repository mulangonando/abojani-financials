from __future__ import annotations

"""Transposed financial-statement loader (half-year P&L).

Unlike the daily series (one date per row), these workbooks are transposed:
line-item labels run DOWN a label column and reporting periods run ACROSS a
header row. This module reads that grid, matches the handful of P&L line items
we need, converts each period column into one :class:`FinancialRecord`, and
reuses the existing ``parse_financials_csv`` + ``ingest_financials`` path.

Adding a new statement workbook means adding a :class:`StatementSpec`; the
engine and matchers are shared.
"""

from dataclasses import dataclass, field
from pathlib import Path
import re

import pandas as pd

from abojani_insight.cleaning import coerce_float, coerce_iso_date
from abojani_insight.ingest.financials import (
    FinancialRecord,
    ingest_financials,
    parse_financials_csv,
)
from abojani_insight.utils_csv import normalize_columns
from abojani_insight.utils_excel import read_xlsx_upload

DATA_ROOT = Path("data/Financial_Modelling_Datasets/Half Year Results_NSE Listed Companies")

# Field -> ordered candidate labels (normalized) + tokens that disqualify a row.
# The matcher takes the first label row that matches and is not disqualified.
_EXCLUDE = ("%", "change", "growth")

_NET_PROFIT_PREFIX = "profit after tax"
_NET_PROFIT_FALLBACKS = ("profit for the year", "profit for the period")
_PBT_PREFIX = "profit before tax"
_REVENUE_CANDIDATES = ("total operating income", "net revenue", "net sales", "total revenue")


@dataclass(frozen=True)
class StatementSpec:
    path: str  # relative to DATA_ROOT
    ticker: str
    period_convention: str  # jun | dec | sep
    sheet: int | str = 0
    label_col: int = 1  # 0-based; column B
    first_period_col: int = 2  # 0-based; column C
    unit_scale: float = 1000.0  # KES billions -> KES millions
    layout: str = "template"  # template | safaricom_v2
    # Optional per-spec override for the net_profit source row. When set, the
    # matcher looks for a row starting with one of these (normalized) labels
    # first, falling back to the default PAT / "profit for the year" logic if
    # none is present on the sheet. Used for Safaricom, whose templates leave
    # group "Profit After Tax" blank for recent halves but populate "Profit
    # Attributable to Owners of the Parent" (consistent with the V2 sheet).
    net_profit_labels: tuple[str, ...] | None = None


@dataclass
class LoadResult:
    path: str
    ticker: str
    periods_in: int = 0
    loaded: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


def _norm(value: object) -> str:
    return " ".join(str(value).split()).lower()


def half_year_period(label: object, convention: str, half: str = "H1") -> tuple[str, str] | None:
    """Map a period-header cell to ``(period_start, period_end)`` ISO dates.

    ``half`` selects H1 (the interim-report half, the default and all most
    templates carry) or H2 (the back half, only sourced from the Safaricom V2
    time-series sheet today — banks/EABL stay H1-only until full-year statements
    are loaded, so H2 for ``jun``/``dec`` is defined but not yet exercised).
    """
    if half not in ("H1", "H2"):
        raise ValueError(f"unknown half {half!r}")
    if convention == "dec":
        # EABL (fiscal yr Jul–Jun): header is an Excel serial = 31-Dec of the
        # period year. H1 = Jul–Dec of that year; H2 = Jan–Jun of the next.
        iso = coerce_iso_date(label, "excel_serial") if isinstance(label, (int, float)) else None
        if iso is None:
            iso = coerce_iso_date(label, "auto")
        if iso is None:
            return None
        year = int(iso[:4])
        if half == "H1":
            return (f"{year:04d}-07-01", f"{year:04d}-12-31")
        return (f"{year + 1:04d}-01-01", f"{year + 1:04d}-06-30")

    year = _extract_year(label)
    if year is None:
        return None
    if convention == "jun":
        # Banks/BAT (fiscal yr Jan–Dec): H1 ends 30 Jun, H2 ends 31 Dec.
        if half == "H1":
            return (f"{year:04d}-01-01", f"{year:04d}-06-30")
        return (f"{year:04d}-07-01", f"{year:04d}-12-31")
    if convention == "sep":
        # Safaricom HYnn = fiscal year 20nn (FY ends 31 March). H1 ends 30 Sep
        # of the prior calendar year; H2 is Oct(prior)–Mar(fiscal-year) and ends
        # 31 March of the labelled year (user convention: "H2 2022 ends Mar 2022").
        end_year = year - 1
        if half == "H1":
            return (f"{end_year:04d}-04-01", f"{end_year:04d}-09-30")
        return (f"{end_year:04d}-10-01", f"{year:04d}-03-31")
    raise ValueError(f"unknown period convention {convention!r}")


def _extract_year(label: object) -> int | None:
    text = str(label)
    groups = re.findall(r"\d+", text)
    if not groups:
        return None
    # Prefer a 4-digit year (e.g. "1H2014", "H1 2014"); else a 2-digit year
    # token (e.g. "1H14" -> ["1","14"] -> 14, "HY17" -> 17). Ignore the lone
    # half-indicator digit.
    four = next((g for g in groups if len(g) >= 4), None)
    if four is not None:
        year = int(four[-4:])
    else:
        two = next((g for g in groups if len(g) == 2), None)
        if two is None:
            return None
        year = 2000 + int(two)
    return year if 2000 <= year <= 2100 else None


def _find_field_row(
    labels: list[str], field_name: str, net_profit_labels: tuple[str, ...] | None = None
) -> int | None:
    norms = [_norm(x) for x in labels]
    if field_name == "net_profit":
        if net_profit_labels:
            # Spec-level override (e.g. Safaricom reads attributable-to-owners
            # instead of group PAT). Fall through to the defaults when none of
            # the override labels are present on this particular sheet.
            for i, n in enumerate(norms):
                if any(n.startswith(p) for p in net_profit_labels) and not any(
                    tok in n for tok in _EXCLUDE
                ):
                    return i
        for i, n in enumerate(norms):
            if n.startswith(_NET_PROFIT_PREFIX) and not any(tok in n for tok in _EXCLUDE):
                return i
        # Fallback for issuers that report the bottom line as "Profit for the
        # year/period" rather than "Profit after tax" (e.g. EABL's statements).
        for i, n in enumerate(norms):
            if any(n.startswith(p) for p in _NET_PROFIT_FALLBACKS) and not any(
                tok in n for tok in _EXCLUDE
            ):
                return i
        return None
    if field_name == "profit_before_tax":
        for i, n in enumerate(norms):
            if (
                n.startswith(_PBT_PREFIX)
                and "exceptional" not in n
                and not any(tok in n for tok in _EXCLUDE)
            ):
                return i
        return None
    if field_name == "revenue":
        for candidate in _REVENUE_CANDIDATES:
            for i, n in enumerate(norms):
                if n == candidate and not any(tok in n for tok in _EXCLUDE):
                    return i
        return None
    raise ValueError(f"unknown field {field_name!r}")


def parse_statement(grid: pd.DataFrame, spec: StatementSpec) -> pd.DataFrame:
    """Turn a raw transposed grid into a long-format financials DataFrame."""
    labels = grid.iloc[:, spec.label_col].tolist()
    header_row = grid.iloc[2]  # period headers live in row 3 (0-based index 2)

    field_rows = {
        "net_profit": _find_field_row(labels, "net_profit", spec.net_profit_labels),
        "profit_before_tax": _find_field_row(labels, "profit_before_tax"),
        "revenue": _find_field_row(labels, "revenue"),
    }
    if field_rows["net_profit"] is None:
        raise ValueError(f"{spec.ticker}: could not locate a 'Profit After Tax' row")

    records: list[dict] = []
    for col in range(spec.first_period_col, grid.shape[1]):
        period = half_year_period(header_row.iloc[col], spec.period_convention)
        if period is None:
            continue
        period_start, period_end = period
        row = {
            "ticker": spec.ticker,
            "period_start": period_start,
            "period_end": period_end,
        }
        for f, r in field_rows.items():
            scaled = None
            if r is not None:
                raw = coerce_float(grid.iat[r, col])
                if raw is not None:
                    scaled = round(raw * spec.unit_scale, 6)
            row[f] = scaled
        if row["net_profit"] is None and row["profit_before_tax"] is None and row["revenue"] is None:
            continue  # empty period column
        records.append(row)

    return pd.DataFrame(records)


def parse_safaricom_v2(grid: pd.DataFrame, spec: StatementSpec) -> pd.DataFrame:
    """Parse the block-structured Safaricom V2 time-series sheet.

    Layout differs from the templates: three stacked blocks (M-Pesa / Total
    Revenues / Profit Attributable), each a label row, then a year-header row,
    then H1 / H2 / Full Year rows. We ingest **both** the H1 and H2 figures for
    Total Revenues (-> revenue) and Profit Attributable to Shareholders
    (-> net_profit; there is no PBT here, and for Safaricom attributable ~= PAT),
    giving a true semiannual series (H1 ends 30 Sep, H2 ends 31 Mar). Year
    headers are fiscal years, mapped with the same `sep` convention as the HY
    templates, so overlapping H1 periods dedupe against the richer template rows;
    H2 (March) periods are unique to this file.
    """
    labels = [_norm(x) for x in grid.iloc[:, spec.label_col].tolist()]

    def block_rows(block_label: str) -> tuple[pd.Series, pd.Series, pd.Series] | None:
        # label row -> header (label+1) -> H1 (label+2) -> H2 (label+3)
        for i, n in enumerate(labels):
            if n == block_label:
                if i + 3 >= len(grid):
                    return None
                return grid.iloc[i + 1], grid.iloc[i + 2], grid.iloc[i + 3]
        return None

    revenue_block = block_rows("total revenues")
    profit_block = block_rows("profit attributable to shareholders")
    if profit_block is None:
        raise ValueError(f"{spec.ticker} V2: could not locate the Profit Attributable block")

    rows: dict[str, dict] = {}

    def ingest_block(
        block: tuple[pd.Series, pd.Series, pd.Series] | None, field_name: str
    ) -> None:
        if block is None:
            return
        header, h1, h2 = block
        for col in range(spec.first_period_col, grid.shape[1]):
            header_cell = header.iloc[col]
            if "f" in str(header_cell).lower():  # skip forecast columns (e.g. 2026f)
                continue
            for half, value_row in (("H1", h1), ("H2", h2)):
                period = half_year_period(header_cell, spec.period_convention, half)
                if period is None:
                    continue
                value = coerce_float(value_row.iloc[col])
                if value is None:
                    continue
                key = f"{period[0]}|{period[1]}"
                row = rows.setdefault(
                    key,
                    {
                        "ticker": spec.ticker,
                        "period_start": period[0],
                        "period_end": period[1],
                        "net_profit": None,
                        "profit_before_tax": None,
                        "revenue": None,
                    },
                )
                row[field_name] = round(value * spec.unit_scale, 6)

    ingest_block(profit_block, "net_profit")
    ingest_block(revenue_block, "revenue")

    return pd.DataFrame(sorted(rows.values(), key=lambda r: r["period_end"]))


def load_statement(spec: StatementSpec, data_root: Path = DATA_ROOT) -> LoadResult:
    result = LoadResult(path=spec.path, ticker=spec.ticker)
    try:
        grid = read_xlsx_upload((data_root / spec.path).read_bytes(), sheet=spec.sheet, header=None)
        if spec.layout == "safaricom_v2":
            long_df = parse_safaricom_v2(grid, spec)
        else:
            long_df = parse_statement(grid, spec)
        result.periods_in = len(long_df)
        if long_df.empty:
            return result
        long_df = normalize_columns(long_df)
        records: list[FinancialRecord] = parse_financials_csv(long_df)
        result.loaded = ingest_financials(records)
        result.skipped = result.periods_in - result.loaded
    except Exception as exc:  # per-file isolation
        result.errors.append(f"{type(exc).__name__}: {exc}")
    return result


def load_all(specs: list[StatementSpec] | None = None, data_root: Path = DATA_ROOT) -> list[LoadResult]:
    return [load_statement(s, data_root) for s in (specs or STATEMENTS)]


# --- descriptor catalogue -----------------------------------------------------

_JUN = [
    ("Absa Bank Kenya H1 Results.xlsx", "ABSA"),
    ("BAT Half Year Results.xlsx", "BAT"),
    ("Coop Half Year Results.xlsx", "COOP"),
    ("DTB Half Year Results.xlsx", "DTK"),
    ("Equity Half Year Results.xlsx", "EQTY"),
    ("I&M Half Year Results.xlsx", "IMH"),
    ("KCB Half Year Results.xlsx", "KCB"),
    ("NCBA Half Year Results.xlsx", "NCBA"),
    ("StanChart Half Year Results.xlsx", "SCBK"),
    ("Stanbic Half Year Results.xlsx", "SBIC"),
]

# Safaricom: three template sheets in one workbook, loaded most-authoritative
# first so INSERT OR IGNORE keeps the best value for overlapping periods.
_SAFARICOM_FILE = "Safaricom_H1 results_HY15_HY2026.xlsx"
_SAFARICOM_SHEETS = [
    "Safaricom_HY_Resulttemplate (3)",  # HY17-HY27, primary
    "Safaricom_HY_Resulttemplate (2)",  # HY15-HY26
    "HY template",  # HY14-HY23
]


def _build_specs() -> list[StatementSpec]:
    out: list[StatementSpec] = []
    for path, ticker in _JUN:
        out.append(StatementSpec(path=path, ticker=ticker, period_convention="jun"))
    # EABL: label column C, periods from column D, December fiscal half.
    out.append(
        StatementSpec(
            path="EABL Half Year Results.xlsx",
            ticker="EABL",
            period_convention="dec",
            label_col=2,
            first_period_col=3,
        )
    )
    for sheet in _SAFARICOM_SHEETS:
        out.append(
            StatementSpec(
                path=_SAFARICOM_FILE,
                ticker="SCOM",
                period_convention="sep",
                sheet=sheet,
                # Safaricom template: labels in col B, periods from col E.
                first_period_col=4,
                # Group "Profit After Tax" is left blank for the most recent
                # halves (HY26/HY27) and mixes in minority/Ethiopia interests in
                # the earlier Ethiopia years; read attributable-to-owners instead
                # so the series is fully populated and consistent with the V2
                # sheet. Both the correct spelling and the workbook's typo
                # ("Atrributable") are covered; sheets lacking the row fall back
                # to the default PAT matcher.
                net_profit_labels=(
                    "profit attributable to shareholders",
                    "profit attributable to owners",
                    "profit atrributable to owners",
                    "profit atrributable to shareholders",
                ),
            )
        )
    # Safaricom V2 time-series — historical back to FY2008; loaded LAST so the
    # richer template rows win on overlapping periods (INSERT OR IGNORE).
    out.append(
        StatementSpec(
            path="Safaricom Time Series Analysis V2.xlsx",
            ticker="SCOM",
            period_convention="sep",
            sheet="Financial Time Series",
            layout="safaricom_v2",
        )
    )
    return out


STATEMENTS: list[StatementSpec] = _build_specs()
