from __future__ import annotations

"""Derive true half-year H2 rows from Full-Year statements.

The source "Half Year Results" workbooks are interim (H1) reports only, so every
issuer had just one period per fiscal year. The companion "Full Year Results"
workbooks give the annual totals; because net_profit / profit_before_tax /
revenue are **flow** lines (they accumulate over the year), the back half is

    H2 = Full-Year  -  H1

computed per (ticker, fiscal year). This module parses each Full-Year workbook,
subtracts the already-ingested H1 figures, and ingests the resulting H2 rows
additively (new period-ends, so existing H1 rows are untouched). Balance-sheet
stocks are never differenced — only the three P&L flows we model.

Conventions (how a Full-Year label maps to the H1 row and the H2 period):
  * ``jun`` — Dec fiscal year (banks, BAT): FY ``Y`` = Jan-Dec Y. H1 ends 30 Jun
    Y, so H2 = FY(Y) - H1(Jun Y), ending 31 Dec Y.
  * ``dec`` — Jun fiscal year (EABL): FY ``E`` = Jul(E-1)-Jun(E). H1 ends 31 Dec
    (E-1), so H2 = FY(E) - H1(Dec E-1), ending 30 Jun E.

Safaricom is already fully semiannual (from the V2 time-series) and is not
processed here. Entities with a Full-Year file but no Half-Year file (BK Group,
Family Bank, HFCB) cannot yield an H2 and are intentionally omitted.
"""

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from abojani_insight.db import get_conn
from abojani_insight.ingest.financials import ingest_financials, parse_financials_csv
from abojani_insight.ingest.statements import _extract_year, _find_field_row
from abojani_insight.cleaning import coerce_float
from abojani_insight.utils_csv import normalize_columns
from abojani_insight.utils_excel import read_xlsx_upload

FY_DATA_ROOT = Path(
    "data/Financial_Modelling_Datasets/Full Year Results_NSE_Listed Companies"
)

_FIELDS = ("net_profit", "profit_before_tax", "revenue")

# EPS is an annual per-share figure (KES/share) and is NOT scaled by unit_scale
# (unlike the KES-billion P&L flows). Matched by its own label set.
_EPS_LABELS = ("earnings per share", "eps")


def _eps_row(labels: list[str]) -> int | None:
    from abojani_insight.ingest.statements import _norm

    for i, label in enumerate(labels):
        n = _norm(label)
        if (n == "eps" or n.startswith("earnings per share")) and "book" not in n and "dividend" not in n:
            return i
    return None


@dataclass(frozen=True)
class FullYearSpec:
    path: str
    ticker: str
    convention: str  # "jun" (Dec fiscal) | "dec" (EABL, Jun fiscal)
    label_col: int
    header_row: int
    first_period_col: int
    sheet: int | str = 0
    unit_scale: float = 1000.0  # KES billions -> KES millions


@dataclass
class FullYearResult:
    path: str
    ticker: str
    fy_years: int = 0
    h2_loaded: int = 0
    skipped_negative: int = 0
    errors: list[str] = field(default_factory=list)


def parse_full_year(grid: pd.DataFrame, spec: FullYearSpec) -> dict[int, dict]:
    """Return ``{fiscal_year: {field: value_in_millions}}`` from a FY workbook.

    The three P&L flows are scaled to KES millions; ``eps`` (when present) is an
    annual per-share figure carried through unscaled.
    """
    labels = grid.iloc[:, spec.label_col].tolist()
    field_rows = {f: _find_field_row(labels, f) for f in _FIELDS}
    eps_row = _eps_row(labels)
    header = grid.iloc[spec.header_row]

    out: dict[int, dict] = {}
    for col in range(spec.first_period_col, grid.shape[1]):
        year = _extract_year(header.iloc[col])
        if year is None:
            continue
        rec: dict[str, float] = {}
        for fname, row in field_rows.items():
            if row is None:
                continue
            value = coerce_float(grid.iloc[row, col])
            if value is not None:
                rec[fname] = round(value * spec.unit_scale, 6)
        if eps_row is not None:
            eps_val = coerce_float(grid.iloc[eps_row, col])
            if eps_val is not None:
                rec["eps"] = round(eps_val, 6)  # per-share: not unit-scaled
        if rec:
            out[year] = rec
    return out


def _h1_by_period_end(conn, ticker: str) -> dict[str, dict]:
    rows = conn.execute(
        "SELECT period_end, net_profit, profit_before_tax, revenue "
        "FROM financials_half_year WHERE ticker = ?",
        (ticker.upper(),),
    ).fetchall()
    return {
        str(r[0]): {"net_profit": r[1], "profit_before_tax": r[2], "revenue": r[3]}
        for r in rows
    }


def _h2_period(convention: str, fy_year: int) -> tuple[str, str, str]:
    """Return ``(h1_period_end, h2_start, h2_end)`` for a fiscal-year label."""
    if convention == "jun":  # Dec fiscal: H1 ends 30 Jun Y, H2 is Jul-Dec Y
        return (f"{fy_year:04d}-06-30", f"{fy_year:04d}-07-01", f"{fy_year:04d}-12-31")
    if convention == "dec":  # Jun fiscal (EABL): H1 ends 31 Dec (E-1), H2 is Jan-Jun E
        return (f"{fy_year - 1:04d}-12-31", f"{fy_year:04d}-01-01", f"{fy_year:04d}-06-30")
    raise ValueError(f"unknown convention {convention!r}")


def derive_h2(spec: FullYearSpec, fy_by_year: dict[int, dict], h1: dict[str, dict]):
    """Build H2 rows (= FY - H1) for the years present in both. Returns the long
    DataFrame plus the count of fields dropped for being implausibly negative."""
    records: list[dict] = []
    skipped_negative = 0
    for year, fy in sorted(fy_by_year.items()):
        h1_end, h2_start, h2_end = _h2_period(spec.convention, year)
        h1_rec = h1.get(h1_end)
        if not h1_rec:
            continue
        row = {
            "ticker": spec.ticker,
            "period_start": h2_start,
            "period_end": h2_end,
            "net_profit": None,
            "profit_before_tax": None,
            "revenue": None,
            # The fiscal year's EPS becomes known at the full-year report, which
            # lands with (or after) this H2 period — the same reporting basis as
            # the H2 flows derived here — so attach it to the H2 row as the
            # latest-known annual per-share figure (a feature, never differenced).
            "eps": fy.get("eps"),
        }
        has_value = False
        for fname in _FIELDS:
            fv, hv = fy.get(fname), h1_rec.get(fname)
            if fv is None or hv is None:
                continue
            h2_val = round(fv - hv, 6)
            if h2_val < 0:
                # A negative flow (esp. revenue) means a source/alignment quirk,
                # not a real half — drop that field rather than inject a bad value.
                skipped_negative += 1
                continue
            row[fname] = h2_val
            has_value = True
        if has_value:
            records.append(row)
    return pd.DataFrame(records), skipped_negative


def load_full_year_file(spec: FullYearSpec, data_root: Path = FY_DATA_ROOT) -> FullYearResult:
    result = FullYearResult(path=spec.path, ticker=spec.ticker)
    try:
        grid = read_xlsx_upload(
            (data_root / spec.path).read_bytes(), sheet=spec.sheet, header=None
        )
        fy_by_year = parse_full_year(grid, spec)
        result.fy_years = len(fy_by_year)
        with get_conn() as conn:
            h1 = _h1_by_period_end(conn, spec.ticker)
        long_df, skipped = derive_h2(spec, fy_by_year, h1)
        result.skipped_negative = skipped
        if long_df.empty:
            return result
        long_df = normalize_columns(long_df)
        records = parse_financials_csv(long_df)
        result.h2_loaded = ingest_financials(records)
    except Exception as exc:  # per-file isolation
        result.errors.append(f"{type(exc).__name__}: {exc}")
    return result


def load_all_full_year(
    specs: list[FullYearSpec] | None = None, data_root: Path = FY_DATA_ROOT
) -> list[FullYearResult]:
    return [load_full_year_file(s, data_root) for s in (specs or FULL_YEAR_STATEMENTS)]


# --- descriptor catalogue (verified against each workbook's layout) -----------
# (label_col, header_row, first_period_col) differ per file; see parse_full_year.
FULL_YEAR_STATEMENTS: list[FullYearSpec] = [
    FullYearSpec("Absa Full Year Results.xlsx", "ABSA", "jun", 1, 2, 2),
    FullYearSpec("BAT_Full Year_Results_.xlsx", "BAT", "jun", 0, 3, 1),
    FullYearSpec("Coop_Full Year Results.xlsx", "COOP", "jun", 1, 2, 2),
    FullYearSpec("DTB Full Year Results.xlsx", "DTK", "jun", 1, 2, 2),
    FullYearSpec("Equity_Full Year Results.xlsx", "EQTY", "jun", 1, 2, 2),
    FullYearSpec("I&M_Full Year Results.xlsx", "IMH", "jun", 1, 2, 2),
    FullYearSpec("KCB_Full Year Results.xlsx", "KCB", "jun", 0, 1, 1),
    FullYearSpec("NCBA_Full Year Results_Since the Merger.xlsx", "NCBA", "jun", 1, 2, 2),
    FullYearSpec("Stanbic Full Year Results.xlsx", "SBIC", "jun", 1, 2, 2),
    FullYearSpec("Standard Chartered Full Year Results.xlsx", "SCBK", "jun", 1, 2, 2),
    FullYearSpec("EABL_Full_Year_Results.xlsx", "EABL", "dec", 1, 2, 2),
]
