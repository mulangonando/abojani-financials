from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd

from abojani_insight.db import get_conn

# Minimum pooled training rows before the ridge model is fit at a given cutoff.
_MIN_TRAIN = 12


def backtest_financials(ticker: str, target: str, method: str = "drift") -> dict:
    """Walk-forward backtest for one ticker.

    ``method``: ``"drift"`` (registered benchmark, default), ``"repeat_last"``
    (flat naive), ``"varx"`` (per-company AR(1)+FX), or any pooled growth model
    (``"ridge"``, ``"elasticnet"``, ``"ols"``, ``"lightgbm"``, ``"tabpfn"``,
    ``"srmr"``). Pooled models and drift each nest a comparison baseline on the
    *identical* held-out points under ``"baseline"`` so the gate is
    apples-to-apples (model → drift; drift → repeat-last).
    """
    from abojani_insight.services.models import REGISTRY

    if method == "repeat_last":
        return _repeat_last_backtest(ticker, target)
    if method == "varx":
        return _varx_backtest(ticker, target)
    if method == "drift" or method in REGISTRY or method == "srmr":
        return _pooled_backtest(ticker, target, primary=method)
    raise ValueError(f"unknown method {method!r}")


def backtest_series(ticker: str, target: str, method: str = "drift") -> dict:
    """Same walk-forward as :func:`backtest_financials`, but also returns the
    per-anchor actual-vs-predicted series (for the dashboard track-record chart).

    Adds a ``"series"`` key: a list of ``{period_end, label, actual, pred,
    base_pred, lower, upper}`` ordered by the predicted period, alongside the
    usual metrics.
    """
    from abojani_insight.services.models import REGISTRY
    from abojani_insight.services.periods import half_year_label

    series: list[dict] = []
    if method == "repeat_last":
        result = _repeat_last_backtest(ticker, target, series=series)
    elif method == "varx":
        result = _varx_backtest(ticker, target, series=series)
    elif method == "drift" or method in REGISTRY or method == "srmr":
        result = _pooled_backtest(ticker, target, primary=method, series=series)
    else:
        raise ValueError(f"unknown method {method!r}")
    series.sort(key=lambda r: r["period_end"])
    for row in series:
        row["label"] = half_year_label(ticker, str(row["period_end"]))
    result["series"] = series
    # Direction-of-change metrics (turn-skill), incl. reversal-recall.
    from abojani_insight.services.direction import directional_metrics

    result["direction"] = directional_metrics(series)
    return result


def _repeat_last_backtest(ticker: str, target: str, series: list | None = None) -> dict:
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
        return _empty_result(ticker, target)

    df = pd.DataFrame(rows, columns=["period_end", "net_profit", "profit_before_tax"])
    if target not in df.columns:
        raise ValueError("Unsupported target")

    pair = df[["period_end", target]].copy()
    pair[target] = pd.to_numeric(pair[target], errors="coerce")
    pair = pair.dropna(subset=[target])
    values = pair[target].to_numpy()
    period_ends = pair["period_end"].astype(str).to_numpy()
    if len(values) < 2:
        return _empty_result(ticker, target)

    abs_errors: list[float] = []
    sq_errors: list[float] = []
    direction_hits = 0
    coverage_hits = 0
    coverage_total = 0

    for i in range(1, len(values)):
        actual = float(values[i])
        prev = float(values[i - 1])
        pred = prev

        error = actual - pred
        abs_errors.append(abs(error))
        sq_errors.append(error ** 2)

        actual_change = actual - prev
        predicted_change = pred - prev
        if np.sign(actual_change) == np.sign(predicted_change):
            direction_hits += 1

        deltas = np.diff(values[:i])
        spread = float(deltas.std(ddof=0)) if len(deltas) > 0 else 0.0
        lower = pred - spread
        upper = pred + spread
        coverage_total += 1
        if lower <= actual <= upper:
            coverage_hits += 1

        if series is not None:
            series.append({
                "period_end": str(period_ends[i]),
                "actual": actual,
                "pred": pred,
                "base_pred": pred,
                "lower": lower,
                "upper": upper,
            })

    return _metrics(ticker, target, "baseline_repeat_last", abs_errors, sq_errors,
                    direction_hits, coverage_hits, coverage_total)


def _ticker_level_hist(matrix, tkr: str, cur_col: str) -> list[tuple[str, float]]:
    """The ticker's (period_end, level) history from the matrix, oldest first."""
    h = (
        matrix[(matrix["ticker"] == tkr) & matrix[cur_col].notna()][["period_end", cur_col]]
        .drop_duplicates()
        .sort_values("period_end")
    )
    return [(str(pe), float(v)) for pe, v in zip(h["period_end"], h[cur_col])]


def _pooled_growth(train, ycol: str, cur_col: str) -> tuple[float, float]:
    """Panel median and std of half-over-half growth over the training rows."""
    g = (train[ycol] / train[cur_col]).replace([np.inf, -np.inf], np.nan).dropna()
    if g.empty:
        return 0.0, 0.0
    return float(g.median()), float(g.std(ddof=0))


def _pooled_backtest(ticker: str, target: str, primary: str, series: list | None = None) -> dict:
    """Pooled walk-forward by half-year for drift or any growth model.

    At each anchor we train only on rows whose target period already ended
    (leakage guard), then score this ticker's held-out point with the primary
    forecaster and its comparison baseline on the identical point. Primary is
    ``"drift"`` (baseline = repeat-last) or a growth model (baseline = drift).
    """
    from abojani_insight.features.half_year import INFERENCE_FLAG, load_feature_matrix
    from abojani_insight.services.baselines import drift_next_level, growth_dispersion
    from abojani_insight.services.models import REGISTRY, SUPPORTED_TARGETS, fit_change_model, predict_growth
    from abojani_insight.services.structural_baselines import fit_panel_srmr, predict_panel_srmr

    if target not in SUPPORTED_TARGETS:
        raise ValueError("Unsupported target")

    is_drift = primary == "drift"
    primary_name = "baseline_drift" if is_drift else f"{primary}_window_growth"
    baseline_name = "baseline_repeat_last" if is_drift else "baseline_drift"

    matrix = load_feature_matrix()
    ycol = f"target_{target}_chg"
    cur_col = f"cur_{target}"
    tkr = ticker.upper()

    pool = matrix[
        (~matrix[INFERENCE_FLAG])
        & matrix[ycol].notna()
        & matrix[cur_col].notna()
        & (matrix[cur_col].abs() > 0)
    ]
    test_anchors = sorted(pool.loc[pool["ticker"] == tkr, "period_end"].unique())
    if not test_anchors:
        return _empty_result(ticker, target, method=primary_name)

    hist = _ticker_level_hist(matrix, tkr, cur_col)

    def _fit_predictor(train):
        """Return (predict_growth_fn, residual_std) for the primary model, or None."""
        if primary in REGISTRY:
            m = fit_change_model(train, target=target, model=primary)
            return (lambda rows: predict_growth(m, rows)), m.residual_std
        if primary == "srmr":
            m = fit_panel_srmr(train, target)
            return (lambda rows: predict_panel_srmr(m, rows)), m.residual_std
        return None  # drift

    p_abs: list[float] = []
    p_sq: list[float] = []
    p_dir = 0
    p_cov_hits = 0
    p_cov_total = 0
    b_abs: list[float] = []
    b_sq: list[float] = []
    b_dir = 0

    for t in test_anchors:
        train = pool[pool["target_period_end"].notna() & (pool["target_period_end"] <= t)]
        if len(train) < _MIN_TRAIN:
            continue
        pooled_med, pooled_std = _pooled_growth(train, ycol, cur_col)
        levels_up_to = [lvl for pe, lvl in hist if pe <= t]

        predictor = None
        resid_std = 0.0
        if not is_drift:
            try:
                fit = _fit_predictor(train)
            except Exception:
                continue  # model couldn't fit at this cutoff; skip the point
            if fit is None:
                continue
            predictor, resid_std = fit

        test = pool[(pool["ticker"] == tkr) & (pool["period_end"] == t)]
        pred_growths = predictor(test) if predictor is not None else [None] * len(test)
        for pred_growth, (_, row) in zip(pred_growths, test.iterrows()):
            cur = float(row[cur_col])
            actual = cur + float(row[ycol])

            drift_pred = drift_next_level(levels_up_to, pooled_med)
            if drift_pred is None:
                drift_pred = cur

            if is_drift:
                pred = drift_pred
                spread = growth_dispersion(levels_up_to, pooled_std)
                base_pred = cur  # repeat-last
            else:
                pred = cur * (1.0 + float(pred_growth))
                spread = abs(cur) * resid_std
                base_pred = drift_pred

            err = actual - pred
            p_abs.append(abs(err))
            p_sq.append(err ** 2)
            if np.sign(actual - cur) == np.sign(pred - cur):
                p_dir += 1
            p_cov_total += 1
            if pred - spread <= actual <= pred + spread:
                p_cov_hits += 1

            b_err = actual - base_pred
            b_abs.append(abs(b_err))
            b_sq.append(b_err ** 2)
            if np.sign(actual - cur) == np.sign(base_pred - cur):
                b_dir += 1

            if series is not None:
                series.append({
                    "period_end": str(row["target_period_end"]),
                    "actual": actual,
                    "pred": float(pred),
                    "base_pred": float(base_pred),
                    "lower": float(pred - spread),
                    "upper": float(pred + spread),
                })

    if not p_abs:
        return _empty_result(ticker, target, method=primary_name)

    result = _metrics(ticker, target, primary_name, p_abs, p_sq,
                      p_dir, p_cov_hits, p_cov_total)
    result["baseline"] = _metrics(ticker, target, baseline_name, b_abs, b_sq,
                                  b_dir, 0, 0)
    return result


def _varx_backtest(ticker: str, target: str, series: list | None = None) -> dict:
    """Per-company walk-forward: AR(1)+FX one-step vs drift on identical points."""
    from abojani_insight.features.half_year import INFERENCE_FLAG, load_feature_matrix
    from abojani_insight.services.baselines import drift_next_level, half_growths
    from abojani_insight.services.models import SUPPORTED_TARGETS
    from abojani_insight.services.structural_baselines import VARX_EXOG, varx_next_level

    if target not in SUPPORTED_TARGETS:
        raise ValueError("Unsupported target")

    matrix = load_feature_matrix()
    tkr = ticker.upper()
    cur_col = f"cur_{target}"
    sub = matrix[(matrix["ticker"] == tkr) & matrix[cur_col].notna()].sort_values("period_end")
    exog_all = sub[list(VARX_EXOG)].to_numpy(dtype=float)
    levels_all = sub[cur_col].astype(float).to_numpy()
    pe_all = sub["period_end"].astype(str).to_numpy()
    ok = ~np.isnan(exog_all).any(axis=1)
    levels_all = levels_all[ok]
    exog_all = exog_all[ok]
    pe_all = pe_all[ok]
    if len(levels_all) < 7:
        return _empty_result(ticker, target, method="varx_ar1_fx")

    p_abs: list[float] = []
    p_sq: list[float] = []
    p_dir = 0
    b_abs: list[float] = []
    b_sq: list[float] = []
    b_dir = 0

    for i in range(6, len(levels_all)):
        train_levels = levels_all[:i].tolist()
        train_exog = exog_all[:i]
        pred = varx_next_level(train_levels, train_exog, exog_all[i - 1])
        if pred is None:
            continue
        cur = float(levels_all[i - 1])
        actual = float(levels_all[i])

        err = actual - pred
        p_abs.append(abs(err))
        p_sq.append(err ** 2)
        if np.sign(actual - cur) == np.sign(pred - cur):
            p_dir += 1

        g = half_growths(train_levels)
        med = float(np.median(g)) if g else 0.0
        base_pred = drift_next_level(train_levels, med) or cur
        b_err = actual - base_pred
        b_abs.append(abs(b_err))
        b_sq.append(b_err ** 2)
        if np.sign(actual - cur) == np.sign(base_pred - cur):
            b_dir += 1

        if series is not None:
            spread = float(np.std(np.diff(train_levels), ddof=0)) if len(train_levels) > 1 else 0.0
            series.append({
                "period_end": str(pe_all[i]),
                "actual": actual,
                "pred": float(pred),
                "base_pred": float(base_pred),
                "lower": float(pred - spread),
                "upper": float(pred + spread),
            })

    if not p_abs:
        return _empty_result(ticker, target, method="varx_ar1_fx")

    result = _metrics(ticker, target, "varx_ar1_fx", p_abs, p_sq, p_dir, 0, 0)
    result["baseline"] = _metrics(ticker, target, "baseline_drift", b_abs, b_sq, b_dir, 0, 0)
    return result


def _metrics(ticker, target, method, abs_errors, sq_errors, direction_hits,
             coverage_hits, coverage_total) -> dict:
    n = len(abs_errors)
    return {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "ticker": ticker.upper(),
        "target": target,
        "method": method,
        "n": n,
        "mae": float(np.mean(abs_errors)) if abs_errors else None,
        "rmse": float(np.sqrt(np.mean(sq_errors))) if sq_errors else None,
        "direction_accuracy": direction_hits / n if n else None,
        "coverage": coverage_hits / coverage_total if coverage_total else None,
    }


def _empty_result(ticker: str, target: str, method: str = "baseline_repeat_last") -> dict:
    return {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "ticker": ticker.upper(),
        "target": target,
        "method": method,
        "n": 0,
        "mae": None,
        "rmse": None,
        "direction_accuracy": None,
        "coverage": None,
    }
