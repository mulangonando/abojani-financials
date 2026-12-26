"""Live same-half nowcast (Phase 5 step 3 — the daily loop, no harvester).

Turns the backtested nowcast into a **running belief about each ticker's CURRENT,
in-progress half**. There is no reported ``result_T`` yet, so we synthesize the
current half as an inference row (NaN target), aggregate its markers over
``[half_start … data_as_of]``, fit the quantile nowcast on all reported history, and
predict — producing a point, a direction, and (for quantile methods) P(down) + an
interval that tightens as the half fills.

**Honesty about freshness.** The belief is only ever "as of the data we actually
have". NSE equities/indices have no live connector (historical xlsx only), so those
markers are frozen at their last load; FX and global macro refresh via
``scripts/refresh_daily.py``. ``data_as_of`` = the newest daily date present, and
``stale_sources`` names any series lagging it, so a thin early-half belief is never
mistaken for a full one. Run the refresh, then this, on a daily schedule.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from abojani_insight.features.nowcast import (
    INFERENCE_FLAG,
    TARGET_PREFIX,
    FeatureSources,
    build_nowcast_matrix,
    feature_columns,
)

FUNDAMENTALS = ("net_profit", "profit_before_tax", "revenue")


def current_half_bounds(convention: str, as_of: str) -> tuple[str, str]:
    """(period_start, period_end) of the half containing ``as_of`` for a fiscal
    convention — mirrors ``ingest.statements.half_year_period`` but keyed on a date.
    """
    d = date.fromisoformat(as_of)
    y, m = d.year, d.month
    if convention == "jun":  # banks/BAT: H1 Jan–Jun, H2 Jul–Dec
        return (f"{y}-01-01", f"{y}-06-30") if m <= 6 else (f"{y}-07-01", f"{y}-12-31")
    if convention == "dec":  # EABL (fiscal Jul–Jun): H1 Jul–Dec, H2 Jan–Jun
        return (f"{y}-07-01", f"{y}-12-31") if m >= 7 else (f"{y}-01-01", f"{y}-06-30")
    if convention == "sep":  # SCOM (fiscal Apr–Mar): H1 Apr–Sep, H2 Oct–Mar
        if 4 <= m <= 9:
            return (f"{y}-04-01", f"{y}-09-30")
        if m >= 10:
            return (f"{y}-10-01", f"{y + 1}-03-31")
        return (f"{y - 1}-10-01", f"{y}-03-31")
    raise ValueError(f"unknown convention {convention!r}")


def _conventions() -> dict[str, str]:
    from abojani_insight.ingest.statements import STATEMENTS
    return {s.ticker: s.period_convention for s in STATEMENTS}


def append_current_half(financials_df: pd.DataFrame, as_of: str) -> pd.DataFrame:
    """Append a synthetic current-half row (NaN target → inference) per ticker whose
    in-progress half is not already reported. Returns a new frame."""
    conv = _conventions()
    rows = [financials_df]
    extra = []
    for ticker, grp in financials_df.groupby("ticker"):
        c = conv.get(str(ticker))
        if c is None:
            continue
        start, end = current_half_bounds(c, as_of)
        if (grp["period_end"].astype(str) == end).any():
            continue  # already reported
        extra.append({"ticker": ticker, "period_start": start, "period_end": end,
                      **{f: None for f in FUNDAMENTALS}})
    if extra:
        rows.append(pd.DataFrame(extra))
    return pd.concat(rows, ignore_index=True)


def _data_as_of(sources: FeatureSources) -> tuple[str, list[str]]:
    """Newest daily date present, and the sources lagging it (stale)."""
    maxes = {
        "fx": sources.fx["date"].astype(str).max() if not sources.fx.empty else None,
        "equity": sources.equity["date"].astype(str).max() if not sources.equity.empty else None,
        "index": sources.index["date"].astype(str).max() if not sources.index.empty else None,
        "policy": sources.policy["date"].astype(str).max() if not sources.policy.empty else None,
    }
    present = {k: v for k, v in maxes.items() if v}
    newest = max(present.values())
    stale = sorted(k for k, v in present.items() if v < newest)
    return newest, stale


def live_nowcast(
    financials_df: pd.DataFrame,
    sources: FeatureSources,
    target: str = "net_profit",
    method: str = "lightgbm_quantile",
    as_of: str | None = None,
    pdown_threshold: float = 0.35,
) -> dict:
    """Compute the live belief for every ticker's current half. Pure (no DB).

    ``as_of`` defaults to the newest daily date present (the belief is "as of the
    data we have"). Returns ``{"as_of","target","method","stale_sources","beliefs":[…]}``
    with one belief per ticker: elapsed_fraction, direction, point growth & level,
    and (quantile methods) P(down) + a downside level and interval.
    """
    data_as_of, stale = _data_as_of(sources)
    as_of = as_of or data_as_of

    fin = append_current_half(financials_df, as_of)
    matrix = build_nowcast_matrix(fin, sources, today=as_of, include_events=False)
    ycol = f"{TARGET_PREFIX}{target}_growth"
    lag1 = f"{target}_lag1"
    cols = feature_columns(matrix)

    live = matrix[matrix[INFERENCE_FLAG]].copy()
    hist = matrix[(~matrix[INFERENCE_FLAG]) & matrix[ycol].notna() & np.isfinite(matrix[ycol])]
    if live.empty or hist.empty:
        return {"as_of": as_of, "target": target, "method": method,
                "stale_sources": stale, "beliefs": []}

    beliefs = _predict_live(method, hist, live, ycol, lag1, cols, pdown_threshold,
                            raw_fin=financials_df)
    return {"as_of": as_of, "data_as_of": data_as_of, "target": target,
            "method": method, "stale_sources": stale, "beliefs": beliefs}


def _seasonal_fy_ratio(
    financials_df: "pd.DataFrame", ticker: str, target: str
) -> tuple["float | None", "float | None"]:
    """Median historical H2/H1 ratio and last full-year total for the ticker/target.

    Used for the H1-current case: ``fy_estimate = H1_nowcast × (1 + median_ratio)``.
    Returns ``(median_ratio, last_fy_total)``; either may be None when history is thin.
    """
    import statistics

    from abojani_insight.services.periods import half_year_label

    grp = financials_df[financials_df["ticker"] == ticker]
    if target not in grp.columns or grp.empty:
        return None, None

    half_map: dict[str, dict[str, float]] = {}  # {fy_label: {H1: v, H2: v}}
    for _, row in grp.iterrows():
        pe = str(row["period_end"])
        label = half_year_label(ticker, pe)
        fy = label.rsplit(" ", 1)[0]  # "FY27 H1" → "FY27"
        half_key = "H1" if label.endswith("H1") else ("H2" if label.endswith("H2") else None)
        if half_key is None:
            continue
        try:
            val = float(row[target])
        except (TypeError, ValueError):
            continue
        if pd.notna(val):
            half_map.setdefault(fy, {})[half_key] = val

    ratios: list[float] = []
    for fy_label in sorted(half_map):
        h1v = half_map[fy_label].get("H1")
        h2v = half_map[fy_label].get("H2")
        if h1v is not None and h2v is not None and h1v != 0:
            ratios.append(h2v / h1v)

    # Most recent completed FY total (last FY with both halves).
    last_fy: float | None = None
    for fy_label in sorted(half_map, reverse=True):
        h1v = half_map[fy_label].get("H1")
        h2v = half_map[fy_label].get("H2")
        if h1v is not None and h2v is not None:
            last_fy = h1v + h2v
            break

    median_ratio = statistics.median(ratios) if ratios else None
    return median_ratio, last_fy


def _predict_live(method, hist, live, ycol, lag1, cols, pdown_threshold,
                  raw_fin: "pd.DataFrame | None" = None) -> list[dict]:
    from abojani_insight.services.nowcast import (
        _fit_point, _fit_quantile, _fit_tabpfn_quantile, _p_down, QUANTILE_TAUS,
        _seasonal_growth,
    )
    from abojani_insight.services.periods import half_year_label

    is_quantile = method in ("lightgbm_quantile", "tabpfn_quantile")
    target = ycol[len(TARGET_PREFIX):-len("_growth")]
    if method == "seasonal":
        g = _seasonal_growth(live, target)
        extras = [{} for _ in range(len(live))]
    elif is_quantile:
        fit = _fit_quantile if method == "lightgbm_quantile" else _fit_tabpfn_quantile
        taus, qmat = fit(hist, ycol, cols)(live)
        med = qmat[:, list(QUANTILE_TAUS).index(0.5)]
        q25 = qmat[:, list(QUANTILE_TAUS).index(0.25)]
        pdown = np.array([_p_down(taus, qmat[r]) for r in range(qmat.shape[0])])
        g = np.where(pdown >= pdown_threshold, np.minimum(med, q25), med)
        q10 = qmat[:, list(QUANTILE_TAUS).index(0.1)]
        q90 = qmat[:, list(QUANTILE_TAUS).index(0.9)]
        extras = [{"p_down": float(pdown[r]), "g_median": float(med[r]),
                   "g_downside_q25": float(q25[r]),
                   "g_lower_q10": float(q10[r]), "g_upper_q90": float(q90[r])}
                  for r in range(len(live))]
    else:
        g = _fit_point(method, hist, ycol, cols)(live)
        extras = [{} for _ in range(len(live))]

    out = []
    for g_hat, extra, (_, row) in zip(g, extras, live.iterrows()):
        base = float(row[lag1]) if pd.notna(row[lag1]) else None
        label = half_year_label(str(row["ticker"]), str(row["period_end"]))
        belief = {
            "ticker": str(row["ticker"]),
            "half_start": str(row["period_start"]),
            "half_end": str(row["period_end"]),
            "label": label,
            # 1 or 2 — lets the client compose a live full-year (H1 actual +
            # nowcast H2) only when the current half is H2.
            "half": 2 if label.endswith("H2") else (1 if label.endswith("H1") else None),
            "elapsed_fraction": float(row["elapsed_fraction"]),
            "prior_level": base,
            "growth": float(g_hat),
            "direction": "down" if g_hat < 0 else "up",
            "point_level": base * (1.0 + float(g_hat)) if base is not None else None,
        }
        if extra:
            belief["p_down"] = extra["p_down"]
            if base is not None:
                belief["downside_level"] = base * (1.0 + extra["g_downside_q25"])
                belief["interval"] = [base * (1.0 + extra["g_lower_q10"]),
                                      base * (1.0 + extra["g_upper_q90"])]
        # Attach fy_estimate (full-year point) and fy_prior (last completed FY) to every
        # belief so callers never have to compose them from prior_level + point_level.
        # H2-current: fy_estimate = H1_actual + H2_nowcast.
        # H1-current: fy_estimate = H1_nowcast + H1_nowcast * median(H2/H1 ratio).
        if raw_fin is not None:
            h2h1_ratio, fy_prior_val = _seasonal_fy_ratio(raw_fin, str(row["ticker"]), target)
            if fy_prior_val is not None:
                belief["fy_prior"] = fy_prior_val
            if belief["half"] == 2 and belief["prior_level"] is not None and belief["point_level"] is not None:
                belief["fy_estimate"] = belief["prior_level"] + belief["point_level"]
            elif belief["half"] == 1 and belief["point_level"] is not None and h2h1_ratio is not None:
                h1_est = belief["point_level"]
                belief["fy_estimate"] = h1_est + h1_est * h2h1_ratio
        elif belief["half"] == 2 and belief["prior_level"] is not None and belief["point_level"] is not None:
            # raw_fin unavailable but H2 composition is always valid
            belief["fy_estimate"] = belief["prior_level"] + belief["point_level"]
        out.append(belief)
    return out


def load_live_nowcast(target: str = "net_profit", method: str = "lightgbm_quantile",
                      as_of: str | None = None, pdown_threshold: float = 0.35) -> dict:
    """DB wrapper for :func:`live_nowcast` — reads the daily sources from SQLite."""
    from abojani_insight.features.nowcast import _build_from_conn  # noqa: F401
    from abojani_insight.db import get_conn

    with get_conn() as c:
        fin = pd.DataFrame(c.execute(
            "SELECT ticker, period_start, period_end, net_profit, profit_before_tax, "
            "revenue FROM financials_half_year").fetchall(),
            columns=["ticker", "period_start", "period_end", *FUNDAMENTALS])
        fx = pd.DataFrame(c.execute("SELECT pair, date, rate FROM fx_rates_daily").fetchall(),
                          columns=["pair", "date", "rate"])
        equity = pd.DataFrame(c.execute(
            "SELECT ticker, date, COALESCE(adj_vwap, close) AS value, volume "
            "FROM equities_prices_daily").fetchall(),
            columns=["ticker", "date", "value", "volume"])
        index = pd.DataFrame(c.execute("SELECT index_code, date, value FROM index_prices_daily").fetchall(),
                             columns=["index_code", "date", "value"])
        policy = pd.DataFrame(c.execute("SELECT series, date, value FROM policy_rates_daily").fetchall(),
                              columns=["series", "date", "value"])
        events = pd.DataFrame(c.execute("SELECT event_type, decision_date, delta FROM events").fetchall(),
                              columns=["event_type", "decision_date", "delta"])
    sources = FeatureSources(fx=fx, equity=equity, index=index, policy=policy, events=events)
    return live_nowcast(fin, sources, target=target, method=method,
                        as_of=as_of, pdown_threshold=pdown_threshold)


__all__ = ["current_half_bounds", "append_current_half", "live_nowcast", "load_live_nowcast"]
