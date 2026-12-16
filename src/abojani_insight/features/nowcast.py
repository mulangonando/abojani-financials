"""Same-half **nowcast** feature builder (Phase 5, step 2).

Where :mod:`abojani_insight.features.half_year` pairs a half's finished window
with the *next* half's change (a forecast), this module re-targets to the
**current half**: it predicts half *T*'s own result from the markers observed
**during T, as of a date `d` inside T**, plus prior halves' (already-reported)
fundamentals. Because cause and result sit in the same period, a within-half
reversal (FX crash, rate spike, selloff) is visible in that half's markers, so
the nowcast can turn with it — the thing `directional_modeling.md` is after.

Design (see `directional_modeling.md` → "Precise nowcast modeling spec"):

* **Unit of prediction** = ``(ticker, half T, as-of date d)``. Each historic half
  is expanded into several rows at snapshot fractions ``f`` of the half elapsed
  (~1..6 months) — *multi-snapshot training*, so the model learns
  *partial-markers(f) → final result* and sharpens as ``f → 1``.
* **Target** = scale-free same-half growth ``g_T = (result_T − result_{T-1}) /
  |result_{T-1}|`` and its sign. ``result_T`` (half T's own figure) is the target,
  **never** a feature — no leakage.
* **A. Anchor features** (constant across a half's snapshots; known before T
  starts): ``{line}_lag1..4``, prior growth ``g_{T-1}``, per-company **seasonal
  mean growth** for this fiscal half, **mean-reversion** z-score of ``result_{T-1}``
  vs its own trailing mean, fiscal-half indicator (H1/H2), period-end month.
* **B. Marker features** (grow with ``f``; aggregated over ``[period_start … d]``):
  the same FX / equity / index / policy / global-macro / event aggregates as the
  forecast matrix but over the **partial** window, plus ``elapsed_fraction`` (f)
  and **run-rate** extrapolations of the cumulative FX / equity moves.

Strict as-of discipline: a snapshot at ``d`` uses only daily data with
``date <= d``; prior-half financials are known; the half's own result is withheld
as the target. The latest half per ticker has no reported ``result_T`` → it is the
live **inference** row (target NaN), snapshotted at today's elapsed fraction.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

# Reuse the forecast matrix's marker aggregators verbatim — same window math,
# only the window end (``d``) and what it's paired with change.
from abojani_insight.features.half_year import (
    FUNDAMENTAL_TARGETS,
    _equity_features,
    _event_features,
    _fx_features,
    _global_macro_features,
    _index_features,
    _is_num,
    _policy_features,
    _to_float,
)
from abojani_insight.features.half_year import FeatureSources  # re-exported for callers

# Snapshot fractions of the half elapsed (~1,2,3,4,5,6 months of a 6-month half).
SNAPSHOTS = (1 / 6, 2 / 6, 3 / 6, 4 / 6, 5 / 6, 1.0)
LAGS = (1, 2, 3, 4)

ID_COLUMNS = (
    "ticker",
    "period_start",
    "period_end",
    "period_index",
    "as_of",
    "elapsed_fraction",
    "fiscal_half",
)
TARGET_PREFIX = "target_"
INFERENCE_FLAG = "is_inference"


def _as_of_date(start: str, end: str, frac: float) -> str:
    s = date.fromisoformat(start)
    e = date.fromisoformat(end)
    span = (e - s).days
    d = s.fromordinal(s.toordinal() + round(span * frac))
    return d.isoformat()


def _fiscal_half(ticker: str, period_end: str) -> str:
    """"H1"/"H2" for this ticker's fiscal calendar, else "" (unknown)."""
    from abojani_insight.services.periods import half_year_label

    label = half_year_label(ticker, period_end)
    if label.endswith("H1"):
        return "H1"
    if label.endswith("H2"):
        return "H2"
    return ""


def _marker_features(sources: FeatureSources, ticker: str, start: str, d: str) -> dict:
    """All current-half markers aggregated over the partial window [start, d]."""
    out: dict = {}
    out.update(_fx_features(sources.fx, start, d))
    out.update(_equity_features(sources.equity, ticker, start, d))
    out.update(_index_features(sources.index, start, d))
    out.update(_policy_features(sources.policy, start, d))
    out.update(_global_macro_features(sources.policy, start, d))
    out.update(_event_features(sources.events, start, d))
    return out


def build_nowcast_matrix(
    financials_df: pd.DataFrame,
    sources: FeatureSources,
    snapshots: tuple[float, ...] = SNAPSHOTS,
    today: str | None = None,
    include_events: bool = False,
) -> pd.DataFrame:
    """Build the multi-snapshot same-half nowcast matrix. Pure — no DB access.

    One row per ``(ticker, half T, snapshot f)``. ``financials_df`` needs columns
    ticker, period_start, period_end, and the :data:`FUNDAMENTAL_TARGETS`. The
    live (latest) half per ticker is emitted once at today's elapsed fraction with
    a NaN target and ``is_inference=True``. ``include_events`` adds the as-of event
    **persistence** features from the curated catalysts; it is **off by default** —
    the curated broad regimes (rate cap, elections, Ethiopia) proved near-redundant
    with the daily-series markers and did not improve direction (see
    `directional_results.md` §Step 3a). Kept as a toggle for finer future catalysts.
    """
    required = {"ticker", "period_start", "period_end", *FUNDAMENTAL_TARGETS}
    missing = required - set(financials_df.columns)
    if missing:
        raise ValueError(f"financials_df missing columns: {sorted(missing)}")

    today = today or date.today().isoformat()
    rows: list[dict] = []

    for ticker, grp in financials_df.groupby("ticker", sort=True):
        grp = grp.sort_values("period_end").reset_index(drop=True)
        # Per-line level history and realized same-half growths (for anchors).
        levels: dict[str, list[float]] = {f: [] for f in FUNDAMENTAL_TARGETS}
        growths: dict[str, list[float]] = {f: [] for f in FUNDAMENTAL_TARGETS}
        # Seasonal growth accumulator keyed by (line, fiscal_half), prior halves only.
        seasonal: dict[tuple[str, str], list[float]] = {}

        for i in range(len(grp)):
            cur = grp.iloc[i]
            ticker_u = str(ticker)
            start, end = str(cur["period_start"]), str(cur["period_end"])
            fhalf = _fiscal_half(ticker_u, end)
            is_live = i == len(grp) - 1 and _target_missing(cur)

            # --- anchor features (known before T starts; constant over snapshots)
            anchor: dict = {}
            for f in FUNDAMENTAL_TARGETS:
                for lag in LAGS:
                    # `levels[f]` is the compact list of realized prior levels
                    # (NaN halves skipped), so lag `k` = the k-th from the end.
                    anchor[f"{f}_lag{lag}"] = (
                        levels[f][-lag] if len(levels[f]) >= lag else float("nan")
                    )
                # prior same-half growth g_{T-1} (last realized growth for the line)
                anchor[f"{f}_prior_growth"] = growths[f][-1] if growths[f] else float("nan")
                # per-company seasonal mean growth for this fiscal half (prior only)
                hist = seasonal.get((f, fhalf), [])
                anchor[f"{f}_seasonal_growth"] = (
                    float(pd.Series(hist).mean()) if hist else float("nan")
                )
                # mean-reversion: z-score of result_{T-1} vs the line's trailing levels
                anchor[f"{f}_revert_z"] = _revert_z(levels[f])
            anchor["period_end_month"] = float(int(end[5:7]))
            anchor["is_H2"] = 1.0 if fhalf == "H2" else 0.0

            # --- targets: same-half growth g_T = (result_T - result_{T-1})/|result_{T-1}|
            targets: dict = {}
            for f in FUNDAMENTAL_TARGETS:
                result_t = _to_float(cur[f])
                prev = levels[f][-1] if levels[f] else float("nan")
                g = (
                    (result_t - prev) / abs(prev)
                    if _is_num(result_t) and _is_num(prev) and prev != 0
                    else float("nan")
                )
                targets[f"{TARGET_PREFIX}{f}_growth"] = g

            # --- snapshot rows
            if is_live:
                span = max(date.fromisoformat(end).toordinal()
                           - date.fromisoformat(start).toordinal(), 1)
                elapsed = (date.fromisoformat(today).toordinal()
                           - date.fromisoformat(start).toordinal())
                fracs = [min(max(elapsed / span, 0.0), 1.0)]
            else:
                fracs = list(snapshots)
            for frac in fracs:
                d = today if is_live else _as_of_date(start, end, frac)
                markers = _marker_features(sources, ticker_u, start, d)
                if include_events:
                    from abojani_insight.features.persistence import persistence_features
                    markers.update(persistence_features(ticker_u, start, d))
                row: dict = {
                    "ticker": ticker_u,
                    "period_start": start,
                    "period_end": end,
                    "period_index": i,
                    "as_of": d,
                    "elapsed_fraction": float(frac),
                    "fiscal_half": fhalf,
                    INFERENCE_FLAG: is_live,
                    **anchor,
                    **markers,
                }
                # run-rate: cumulative move extrapolated to full-half (÷ elapsed).
                for key in ("fx_USDKES_ret", "eq_ret"):
                    val = markers.get(key)
                    row[f"{key}_runrate"] = (
                        float(val) / frac if val is not None and _is_num(val) and frac > 0
                        else float("nan")
                    )
                row.update(targets if not is_live else {k: float("nan") for k in targets})
                rows.append(row)

            # advance history AFTER emitting T (so T's anchors never see T)
            for f in FUNDAMENTAL_TARGETS:
                result_t = _to_float(cur[f])
                prev = levels[f][-1] if levels[f] else float("nan")
                if _is_num(result_t):
                    if _is_num(prev) and prev != 0:
                        g = (result_t - prev) / abs(prev)
                        growths[f].append(g)
                        seasonal.setdefault((f, fhalf), []).append(g)
                    levels[f].append(result_t)

    return pd.DataFrame(rows)


def _target_missing(row) -> bool:
    return not any(_is_num(_to_float(row[f])) for f in FUNDAMENTAL_TARGETS)


def _revert_z(levels: list[float]) -> float:
    """z-score of the most recent level vs the line's trailing history."""
    if len(levels) < 3:
        return float("nan")
    s = pd.Series(levels)
    mean = float(s.mean())
    std = float(s.std(ddof=0))
    if std == 0:
        return 0.0
    return (levels[-1] - mean) / std


def feature_columns(matrix: pd.DataFrame) -> list[str]:
    """Model-input columns: everything except ids, targets, and the flag."""
    return [
        c
        for c in matrix.columns
        if c not in ID_COLUMNS
        and c != INFERENCE_FLAG
        and not c.startswith(TARGET_PREFIX)
    ]


def load_nowcast_matrix(conn=None, snapshots: tuple[float, ...] = SNAPSHOTS,
                        today: str | None = None, include_events: bool = False) -> pd.DataFrame:
    """Read the daily sources from SQLite and build the nowcast matrix.

    Mirrors :func:`abojani_insight.features.half_year.load_feature_matrix`'s DB
    reads but is uncached (the nowcast matrix is ~6× larger and only used by the
    offline backtest / report, not request-path serving).
    """
    from abojani_insight.features.half_year import _load_with_conn  # noqa: F401 (schema ref)

    if conn is None:
        from abojani_insight.db import get_conn

        with get_conn() as c:
            return _build_from_conn(c, snapshots, today, include_events)
    return _build_from_conn(conn, snapshots, today, include_events)


def _build_from_conn(conn, snapshots, today, include_events=True) -> pd.DataFrame:
    fin = pd.DataFrame(
        conn.execute(
            "SELECT ticker, period_start, period_end, net_profit, "
            "profit_before_tax, revenue FROM financials_half_year"
        ).fetchall(),
        columns=["ticker", "period_start", "period_end", "net_profit",
                 "profit_before_tax", "revenue"],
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
        conn.execute("SELECT event_type, decision_date, delta FROM events").fetchall(),
        columns=["event_type", "decision_date", "delta"],
    )
    return build_nowcast_matrix(
        fin,
        FeatureSources(fx=fx, equity=equity, index=index, policy=policy, events=events),
        snapshots=snapshots,
        today=today,
        include_events=include_events,
    )


__all__ = [
    "build_nowcast_matrix",
    "load_nowcast_matrix",
    "feature_columns",
    "FeatureSources",
    "SNAPSHOTS",
    "INFERENCE_FLAG",
    "TARGET_PREFIX",
    "ID_COLUMNS",
]
