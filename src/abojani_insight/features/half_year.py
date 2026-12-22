"""Half-year feature builder (Phase 3, backlog item M2).

Assembles one training row per **(ticker, half-year period)**: daily FX / policy
/ equity / index signals aggregated over the reporting window, plus lagged
fundamentals, with the target set to the **next** half-year's change in the
P&L line. See the feature contract in ``data_specification.md`` (WS6-T3, lines
~737-747) and ``technical.md`` (lines ~109-118).

Two entry points, mirroring the ingest layer's reader/parser split:

* :func:`build_feature_matrix` — pure assembler over dependency-injected
  DataFrames (unit-testable without a database).
* :func:`load_feature_matrix` — thin wrapper that reads the daily sources from
  SQLite via ``get_conn`` and calls the pure assembler.

No-leakage rule: every feature for period P is known by ``period_end`` of P; the
target is the change into period P+1, which is strictly later. The latest period
per ticker has no P+1, so its target is NaN and it is the *inference* row.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from abojani_insight.features import windows as W

# --- source configuration -----------------------------------------------------

FX_PAIRS = ("USDKES", "EURKES", "GBPKES", "JPYKES")
# Pairs that also get the path/timing shape features (level dispersion, peak/
# trough displacement, pullback, and timing). USD/KES only for now — see
# `_fx_features`.
FX_SHAPE_PAIRS = ("USDKES",)
INDEX_CODES = ("NSE20", "NASI")
# Kenyan policy/macro series that most plausibly drive bank/corporate earnings.
POLICY_SERIES = ("KE_CBR", "KE_TBILL_91D", "KE_INFLATION_MONTHLY", "KE_GDP_REAL_GROWTH")
# Global macro (FRED, source='fred'): gm_* feature name -> policy_rates series.
GM_SERIES = {
    "gm_us_policy_rate": "US_FEDFUNDS",
    "gm_us_10y": "US_DGS10",
    "gm_brent": "BRENT_OIL",
    "gm_usd_index": "USD_INDEX",
}
# Policy-event type the evt_* features read (derived CBR decisions).
CBR_EVENT_TYPE = "policy_rate_cbr"

FUNDAMENTAL_TARGETS = ("net_profit", "profit_before_tax", "revenue")
# Fundamentals carried as current + lagged *features*. EPS joins the three P&L
# flows here but is never a forecast target (it is an annual per-share figure,
# retained as a feature per data_specification.md). Optional in the input frame:
# absent → emitted as NaN so the matrix schema stays stable.
FEATURE_FUNDAMENTALS = (*FUNDAMENTAL_TARGETS, "eps")
LAGS = (1, 2, 3, 4)

# Columns that are identifiers or targets, never fed to the model.
ID_COLUMNS = ("ticker", "period_start", "period_end", "period_index", "target_period_end")
TARGET_PREFIX = "target_"
INFERENCE_FLAG = "is_inference"

# Features whose source data is not loaded yet (Phase 1 announcements). Emitted
# as NaN so the matrix schema is stable and they light up once the loader lands.
# (gm_* and evt_* used to live here; they are now populated from FRED and the
# derived CBR events respectively.) See data_specification.md lines ~741-746.
STUB_COLUMNS = (
    "ann_count",            # company announcements over window (Phase 1)
)


@dataclass(frozen=True)
class FeatureSources:
    """Daily/reference frames the builder reads. Any may be empty."""

    fx: pd.DataFrame        # columns: pair, date, rate
    equity: pd.DataFrame    # columns: ticker, date, value (adj_vwap|close), volume
    index: pd.DataFrame     # columns: index_code, date, value
    policy: pd.DataFrame    # columns: series, date, value  (Kenyan + FRED global)
    events: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(
        columns=["event_type", "decision_date", "delta"]))


def _fx_features(fx: pd.DataFrame, start: str, end: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for pair in FX_PAIRS:
        win = W.window_slice(fx[fx["pair"] == pair], start, end)
        out[f"fx_{pair}_mean"] = W.mean_level(win, "rate")
        out[f"fx_{pair}_ret"] = W.cumulative_return(win, "rate")
        out[f"fx_{pair}_vol"] = W.volatility(win, "rate")
    # Path/timing shape features (ported from the original Safaricom FX
    # engineering) only for USD/KES — the pair that drives NSE earnings — to
    # keep the column count sane on this small panel. Extend FX_SHAPE_PAIRS to
    # add EUR/GBP/JPY if they earn their keep.
    for pair in FX_SHAPE_PAIRS:
        win = W.window_slice(fx[fx["pair"] == pair], start, end)
        shape = W.shape_timing_features(win, "rate")
        for key in W.SHAPE_TIMING_KEYS:
            out[f"fx_{pair}_{key}"] = shape[key]
    return out


def _equity_features(equity: pd.DataFrame, ticker: str, start: str, end: str) -> dict[str, float]:
    win = W.window_slice(equity[equity["ticker"] == ticker], start, end)
    return {
        "eq_ret": W.cumulative_return(win, "value"),
        "eq_vol": W.volatility(win, "value"),
        "eq_volume_mean": W.mean_level(win, "volume"),
    }


def _index_features(index: pd.DataFrame, start: str, end: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for code in INDEX_CODES:
        win = W.window_slice(index[index["index_code"] == code], start, end)
        out[f"idx_{code}_ret"] = W.cumulative_return(win, "value")
        out[f"idx_{code}_vol"] = W.volatility(win, "value")
    return out


def _policy_features(policy: pd.DataFrame, start: str, end: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for series in POLICY_SERIES:
        win = W.window_slice(policy[policy["series"] == series], start, end)
        level, change = W.level_and_change(win, "value")
        out[f"pol_{series}_level"] = level
        out[f"pol_{series}_chg"] = change
    return out


def _global_macro_features(policy: pd.DataFrame, start: str, end: str) -> dict[str, float]:
    """gm_* level + change over the window, from the FRED series in `policy`."""
    out: dict[str, float] = {}
    for feat, series in GM_SERIES.items():
        win = W.window_slice(policy[policy["series"] == series], start, end)
        level, change = W.level_and_change(win, "value")
        out[f"{feat}_level"] = level
        out[f"{feat}_chg"] = change
    return out


def _event_features(events: pd.DataFrame, start: str, end: str) -> dict[str, float]:
    """evt_* from CBR decision events: count in window, last delta, days-since."""
    out = {"evt_count": 0.0, "evt_last_delta": float("nan"), "evt_days_since": float("nan")}
    if events.empty:
        return out
    cbr = events[events["event_type"] == CBR_EVENT_TYPE]
    if cbr.empty:
        return out
    dates = cbr["decision_date"].astype(str)
    in_window = cbr[(dates >= start) & (dates <= end)]
    out["evt_count"] = float(len(in_window))
    # Most recent decision on or before period_end.
    prior = cbr[dates <= end].sort_values("decision_date")
    if not prior.empty:
        last = prior.iloc[-1]
        out["evt_last_delta"] = _to_float(last["delta"])
        out["evt_days_since"] = float(_days_between(str(last["decision_date"]), end))
    return out


def _days_between(start: str, end: str) -> int:
    from datetime import date

    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def build_feature_matrix(
    financials_df: pd.DataFrame, sources: FeatureSources
) -> pd.DataFrame:
    """Build the (ticker, half-year) feature matrix. Pure — no DB access.

    ``financials_df`` must have columns ticker, period_start, period_end,
    net_profit, profit_before_tax, revenue. Returns one row per input period,
    with the target set from the *next* period of the same ticker.
    """
    required = {"ticker", "period_start", "period_end", *FUNDAMENTAL_TARGETS}
    missing = required - set(financials_df.columns)
    if missing:
        raise ValueError(f"financials_df missing columns: {sorted(missing)}")

    rows: list[dict] = []
    for ticker, grp in financials_df.groupby("ticker", sort=True):
        grp = grp.sort_values("period_end").reset_index(drop=True)
        for i in range(len(grp)):
            cur = grp.iloc[i]
            start, end = str(cur["period_start"]), str(cur["period_end"])
            row: dict = {
                "ticker": ticker,
                "period_start": start,
                "period_end": end,
                "period_index": i,
            }

            # Current (known-at-period-end) fundamentals + EPS.
            for f in FEATURE_FUNDAMENTALS:
                row[f"cur_{f}"] = _to_float(cur[f]) if f in grp.columns else float("nan")

            # Lagged fundamentals + a short-horizon change.
            for f in FEATURE_FUNDAMENTALS:
                present = f in grp.columns
                for lag in LAGS:
                    j = i - lag
                    row[f"{f}_lag{lag}"] = (
                        _to_float(grp.iloc[j][f]) if present and j >= 0 else float("nan")
                    )
                lag1 = row[f"{f}_lag1"]
                row[f"{f}_chg_lag1"] = (
                    row[f"cur_{f}"] - lag1
                    if _is_num(row[f"cur_{f}"]) and _is_num(lag1)
                    else float("nan")
                )

            # Daily-source window aggregates.
            row.update(_fx_features(sources.fx, start, end))
            row.update(_equity_features(sources.equity, ticker, start, end))
            row.update(_index_features(sources.index, start, end))
            row.update(_policy_features(sources.policy, start, end))
            row.update(_global_macro_features(sources.policy, start, end))
            row.update(_event_features(sources.events, start, end))

            # Not-yet-loaded sources (stable schema, filled later).
            for col in STUB_COLUMNS:
                row[col] = float("nan")

            # Targets: change into the next half-year (NaN for the latest period).
            has_next = i + 1 < len(grp)
            row[INFERENCE_FLAG] = not has_next
            row["target_period_end"] = str(grp.iloc[i + 1]["period_end"]) if has_next else None
            for f in FUNDAMENTAL_TARGETS:
                if has_next:
                    nxt = _to_float(grp.iloc[i + 1][f])
                    row[f"{TARGET_PREFIX}{f}_chg"] = (
                        nxt - row[f"cur_{f}"]
                        if _is_num(nxt) and _is_num(row[f"cur_{f}"])
                        else float("nan")
                    )
                else:
                    row[f"{TARGET_PREFIX}{f}_chg"] = float("nan")

            rows.append(row)

    return pd.DataFrame(rows)


def feature_columns(matrix: pd.DataFrame) -> list[str]:
    """Model-input columns: everything except ids, targets, and the flag."""
    return [
        c
        for c in matrix.columns
        if c not in ID_COLUMNS
        and c != INFERENCE_FLAG
        and not c.startswith(TARGET_PREFIX)
    ]


_MATRIX_CACHE: dict = {"fingerprint": None, "matrix": None}

# A prebuilt matrix (with the DB fingerprint it was built from) can be shipped in
# the image so a small instance never rebuilds it from ~120k daily rows at
# request time. Written by scripts/build_feature_cache.py; loaded when fresh.
from pathlib import Path as _Path

_MATRIX_PICKLE = _Path(__file__).resolve().parents[3] / "data" / "feature_matrix.pkl"


def save_feature_matrix(path: "_Path | None" = None) -> _Path:
    """Build the matrix from the DB and pickle it with its fingerprint."""
    from abojani_insight.db import get_conn

    dest = path or _MATRIX_PICKLE
    with get_conn() as c:
        payload = {"fingerprint": _db_fingerprint(c), "matrix": _load_with_conn(c)}
    pd.to_pickle(payload, dest)
    return dest


def _load_prebuilt_if_fresh(fingerprint) -> pd.DataFrame | None:
    """Return the shipped prebuilt matrix iff it matches the current DB."""
    if not _MATRIX_PICKLE.exists():
        return None
    try:
        payload = pd.read_pickle(_MATRIX_PICKLE)
        if payload.get("fingerprint") == fingerprint:
            return payload["matrix"]
    except Exception:
        return None
    return None


def _db_fingerprint(conn) -> tuple:
    """Cheap signature of the source tables — (row count, max date) per table.

    Changes whenever any source is re-ingested, so the cached matrix is reused
    only while the underlying data is unchanged (sub-millisecond to compute).
    """

    def probe(sql: str):
        try:
            return tuple(conn.execute(sql).fetchone())
        except Exception:
            return None

    return (
        probe("SELECT COUNT(*), COALESCE(MAX(period_end), '') FROM financials_half_year"),
        probe("SELECT COUNT(*), COALESCE(MAX(date), '') FROM fx_rates_daily"),
        probe("SELECT COUNT(*), COALESCE(MAX(date), '') FROM equities_prices_daily"),
        probe("SELECT COUNT(*), COALESCE(MAX(date), '') FROM index_prices_daily"),
        probe("SELECT COUNT(*), COALESCE(MAX(date), '') FROM policy_rates_daily"),
        probe("SELECT COUNT(*), COALESCE(MAX(decision_date), '') FROM events"),
    )


def clear_feature_cache() -> None:
    """Drop the cached feature matrix (call after an ingest in the same process)."""
    _MATRIX_CACHE["fingerprint"] = None
    _MATRIX_CACHE["matrix"] = None


def load_feature_matrix(conn=None) -> pd.DataFrame:
    """Read the daily sources from SQLite and build the matrix.

    The result is cached per process and reused while a cheap DB fingerprint is
    unchanged, so repeated forecasts/backtests don't rebuild it (~2.5s) every
    call. An explicit ``conn`` (tests) bypasses the cache for isolation. Callers
    get a defensive copy.
    """
    if conn is not None:
        return _load_with_conn(conn)
    from abojani_insight.db import get_conn

    with get_conn() as c:
        fingerprint = _db_fingerprint(c)
        cached = _MATRIX_CACHE["matrix"]
        if cached is not None and _MATRIX_CACHE["fingerprint"] == fingerprint:
            return cached.copy()
        # Prefer a shipped prebuilt matrix (no heavy build on small instances);
        # fall back to building from the DB if it's missing or stale.
        matrix = _load_prebuilt_if_fresh(fingerprint)
        if matrix is None:
            matrix = _load_with_conn(c)
        _MATRIX_CACHE["fingerprint"] = fingerprint
        _MATRIX_CACHE["matrix"] = matrix
        return matrix.copy()


def _load_with_conn(conn) -> pd.DataFrame:
    fin = pd.DataFrame(
        conn.execute(
            "SELECT ticker, period_start, period_end, net_profit, "
            "profit_before_tax, revenue, eps FROM financials_half_year"
        ).fetchall(),
        columns=["ticker", "period_start", "period_end", "net_profit",
                 "profit_before_tax", "revenue", "eps"],
    )
    fx = pd.DataFrame(
        conn.execute("SELECT pair, date, rate FROM fx_rates_daily").fetchall(),
        columns=["pair", "date", "rate"],
    )
    equity = pd.DataFrame(
        conn.execute(
            "SELECT ticker, date, COALESCE(adj_vwap, close) AS value, volume "
            "FROM equities_prices_daily"
        ).fetchall(),
        columns=["ticker", "date", "value", "volume"],
    )
    index = pd.DataFrame(
        conn.execute("SELECT index_code, date, value FROM index_prices_daily").fetchall(),
        columns=["index_code", "date", "value"],
    )
    policy = pd.DataFrame(
        conn.execute("SELECT series, date, value FROM policy_rates_daily").fetchall(),
        columns=["series", "date", "value"],
    )
    events = pd.DataFrame(
        conn.execute(
            "SELECT event_type, decision_date, delta FROM events"
        ).fetchall(),
        columns=["event_type", "decision_date", "delta"],
    )
    return build_feature_matrix(
        fin,
        FeatureSources(fx=fx, equity=equity, index=index, policy=policy, events=events),
    )


def _to_float(value: object) -> float:
    try:
        if value is None:
            return float("nan")
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def _is_num(value: float) -> bool:
    return value == value  # False for NaN
