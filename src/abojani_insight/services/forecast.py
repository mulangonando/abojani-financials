from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from abojani_insight.db import get_conn


@dataclass(frozen=True)
class FxForecast:
    pair: str
    horizon: str
    expected_range: tuple[float, float]
    direction_prob: dict[str, float]
    method: str


def fx_forecast(pair: str, horizon_days: int) -> FxForecast:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT date, rate FROM fx_rates_daily
            WHERE pair = ?
            ORDER BY date ASC
            """,
            (pair.upper(),),
        ).fetchall()

    df = pd.DataFrame(rows, columns=["date", "rate"])
    df["rate"] = pd.to_numeric(df["rate"], errors="coerce")
    df = df.dropna(subset=["rate"])

    if df.empty:
        raise ValueError("No FX data available")

    returns = df["rate"].pct_change().dropna()
    vol = float(returns.tail(60).std(ddof=0)) if not returns.empty else 0.0
    last_rate = float(df["rate"].iloc[-1])

    scale = np.sqrt(horizon_days)
    expected_range = (last_rate * (1 - vol * scale), last_rate * (1 + vol * scale))

    up_prob = 0.5 if returns.empty else float((returns > 0).mean())
    direction_prob = {"up": up_prob, "down": 1 - up_prob}

    return FxForecast(
        pair=pair.upper(),
        horizon=f"{horizon_days}d",
        expected_range=expected_range,
        direction_prob=direction_prob,
        method="volatility_baseline",
    )


@dataclass(frozen=True)
class FinancialsForecast:
    ticker: str
    target: str
    horizon: str
    point_estimate: float | None
    expected_range: tuple[float, float] | None
    method: str
    drivers: tuple[tuple[str, float], ...] | None = None


def financials_forecast(ticker: str, target: str, method: str = "auto") -> FinancialsForecast:
    """Forecast the next half-year P&L line.

    ``method``: ``"drift"`` (per-company growth baseline — registered benchmark
    and default), ``"repeat_last"`` (flat naive), a growth model from the
    registry (``"ridge"``, ``"elasticnet"``, ``"ols"``, ``"lightgbm"``,
    ``"tabpfn"``), ``"srmr"`` (shared-regime Markov), ``"varx"`` (per-company
    AR(1)+FX), or ``"auto"`` — use ridge only if it beats drift on this ticker's
    walk-forward backtest, else fall back to drift (the ship gate).
    """
    from abojani_insight.services.models import REGISTRY

    if method == "repeat_last":
        return _repeat_last_forecast(ticker, target)
    if method == "drift":
        return _drift_forecast(ticker, target) or _repeat_last_forecast(ticker, target)
    if method == "varx":
        return _varx_forecast(ticker, target) or _drift_forecast(ticker, target) \
            or _repeat_last_forecast(ticker, target)
    if method in REGISTRY or method == "srmr":
        return _model_forecast(ticker, target, method) or _drift_forecast(ticker, target) \
            or _repeat_last_forecast(ticker, target)
    if method == "auto":
        if _ridge_beats_baseline(ticker, target):
            ridge = _model_forecast(ticker, target, "ridge")
            if ridge is not None:
                return ridge
        return _drift_forecast(ticker, target) or _repeat_last_forecast(ticker, target)
    raise ValueError(f"unknown method {method!r}")


def _all_levels(conn, target: str) -> dict[str, list[float]]:
    """Per-ticker ordered level history for ``target`` (non-null, by period_end)."""
    rows = conn.execute(
        f"SELECT ticker, period_end, {target} FROM financials_half_year "
        f"WHERE {target} IS NOT NULL ORDER BY ticker, period_end ASC"
    ).fetchall()
    out: dict[str, list[float]] = {}
    for tk, _pe, val in rows:
        out.setdefault(tk, []).append(float(val))
    return out


def _drift_forecast(ticker: str, target: str) -> FinancialsForecast | None:
    """Per-company drift: last level grown by typical half-over-half growth."""
    from abojani_insight.services.baselines import (
        drift_next_level,
        growth_dispersion,
        half_growths,
        pooled_median_growth,
    )

    if target not in ("net_profit", "profit_before_tax"):
        return None

    with get_conn() as conn:
        by_ticker = _all_levels(conn, target)

    levels = by_ticker.get(ticker.upper())
    if not levels:
        return None

    pooled = pooled_median_growth(list(by_ticker.values()))
    pooled_std = 0.0
    all_growths = [g for lv in by_ticker.values() for g in half_growths(lv)]
    if len(all_growths) >= 2:
        import numpy as np

        pooled_std = float(np.std(all_growths, ddof=0))

    point = drift_next_level(levels, pooled)
    if point is None:
        return None
    spread = growth_dispersion(levels, pooled_std)

    return FinancialsForecast(
        ticker=ticker.upper(),
        target=target,
        horizon="half-year",
        point_estimate=point,
        expected_range=(point - spread, point + spread),
        method="baseline_drift",
    )


def _repeat_last_forecast(ticker: str, target: str) -> FinancialsForecast:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT period_end, net_profit, profit_before_tax
            FROM financials_half_year
            WHERE ticker = ?
            ORDER BY period_end ASC
            """,
            (ticker.upper(),),
        ).fetchall()

    if not rows:
        return FinancialsForecast(
            ticker=ticker.upper(),
            target=target,
            horizon="half-year",
            point_estimate=None,
            expected_range=None,
            method="baseline_repeat_last",
        )

    df = pd.DataFrame(rows, columns=["period_end", "net_profit", "profit_before_tax"])
    if target not in df.columns:
        raise ValueError("Unsupported target")

    values = pd.to_numeric(df[target], errors="coerce").dropna()
    if values.empty:
        return FinancialsForecast(
            ticker=ticker.upper(),
            target=target,
            horizon="half-year",
            point_estimate=None,
            expected_range=None,
            method="baseline_repeat_last",
        )

    last_value = float(values.iloc[-1])
    deltas = values.diff().dropna()
    spread = float(deltas.std(ddof=0)) if not deltas.empty else 0.0
    expected_range = (last_value - spread, last_value + spread)

    return FinancialsForecast(
        ticker=ticker.upper(),
        target=target,
        horizon="half-year",
        point_estimate=last_value,
        expected_range=expected_range,
        method="baseline_repeat_last",
    )


def _model_forecast(ticker: str, target: str, method: str) -> FinancialsForecast | None:
    """Pooled growth model (registry or SRMR) → next-half level for one ticker.

    Returns None (caller falls back to drift) if the target is unsupported, the
    model can't fit, there is no inference row, or the current level is unknown.
    """
    from abojani_insight.features.half_year import INFERENCE_FLAG, load_feature_matrix
    from abojani_insight.services.models import (
        REGISTRY,
        SUPPORTED_TARGETS,
        fit_change_model,
        predict_growth,
        top_drivers,
    )
    from abojani_insight.services.structural_baselines import (
        fit_panel_srmr,
        predict_panel_srmr,
    )

    if target not in SUPPORTED_TARGETS:
        return None

    matrix = load_feature_matrix()
    tkr = ticker.upper()
    inf = matrix[(matrix["ticker"] == tkr) & (matrix[INFERENCE_FLAG])]
    if inf.empty:
        return None
    row = inf.iloc[[-1]]
    current = float(row[f"cur_{target}"].iloc[0])
    if current != current or current == 0:  # NaN/zero current level → can't anchor
        return None

    try:
        if method == "srmr":
            fitted = fit_panel_srmr(matrix, target)
            growth = float(predict_panel_srmr(fitted, row)[0])
            spread = abs(current) * fitted.residual_std
            drivers: tuple = ()
            n_train = fitted.n_train
            label = f"srmr_shared_regime ({n_train} train rows)"
        elif method in REGISTRY:
            model = fit_change_model(matrix, target=target, model=method)
            growth = float(predict_growth(model, row)[0])
            spread = abs(current) * model.residual_std
            drivers = tuple(top_drivers(model, k=5))
            label = f"{method}_window_growth ({model.n_train} train rows)"
        else:
            return None
    except Exception:
        return None

    point = current * (1.0 + growth)
    return FinancialsForecast(
        ticker=tkr,
        target=target,
        horizon="half-year",
        point_estimate=point,
        expected_range=(point - spread, point + spread),
        method=label,
        drivers=drivers or None,
    )


def _varx_forecast(ticker: str, target: str) -> FinancialsForecast | None:
    """Per-company AR(1)+FX one-step forecast of the target level."""
    from abojani_insight.features.half_year import INFERENCE_FLAG, load_feature_matrix
    from abojani_insight.services.models import SUPPORTED_TARGETS
    from abojani_insight.services.structural_baselines import VARX_EXOG, varx_next_level

    if target not in SUPPORTED_TARGETS:
        return None

    matrix = load_feature_matrix()
    tkr = ticker.upper()
    sub = matrix[matrix["ticker"] == tkr].sort_values("period_end")
    hist = sub[sub[f"cur_{target}"].notna()]
    if len(hist) < 6:
        return None
    levels = hist[f"cur_{target}"].astype(float).tolist()
    exog = hist[list(VARX_EXOG)].to_numpy(dtype=float)
    # Drop rows with NaN exog (early pre-FX periods) keeping alignment.
    import numpy as np

    ok = ~np.isnan(exog).any(axis=1)
    levels = [lvl for lvl, keep in zip(levels, ok) if keep]
    exog = exog[ok]
    if len(levels) < 6:
        return None
    next_exog = exog[-1]  # persistence: reuse the latest FX window
    point = varx_next_level(levels, exog, next_exog)
    if point is None:
        return None
    # Interval from the series' own step-to-step dispersion.
    diffs = np.diff(levels)
    spread = float(np.std(diffs, ddof=0)) if len(diffs) else 0.0
    return FinancialsForecast(
        ticker=tkr,
        target=target,
        horizon="half-year",
        point_estimate=point,
        expected_range=(point - spread, point + spread),
        method=f"varx_ar1_fx ({len(levels)} obs)",
    )


def _ridge_beats_baseline(ticker: str, target: str) -> bool:
    """True if ridge's walk-forward MAE ≤ drift's on identical points."""
    from abojani_insight.services.backtest import backtest_financials

    try:
        ridge = backtest_financials(ticker, target, method="ridge")
    except Exception:
        return False
    base = ridge.get("baseline") or {}
    if not ridge.get("mae") or not base.get("mae"):
        return False
    return ridge["mae"] <= base["mae"]


def forecast_metadata() -> dict:
    return {"as_of": datetime.now(timezone.utc).isoformat(), "schema_version": "0.1"}
