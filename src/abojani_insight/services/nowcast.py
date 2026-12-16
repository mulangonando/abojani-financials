"""Same-half **nowcast** walk-forward backtest (Phase 5, step 2).

Scores the nowcast matrix (:mod:`abojani_insight.features.nowcast`) on the
*direction* goal rather than MAE. The question it answers: having re-targeted to
the current half and fed the model the markers observed **so far** (at each
snapshot of the half), do we call turns — especially the downs and reversals —
better than the next-half forecast baseline (Phase 5 step 1)?

Walk-forward & leakage: test halves are grouped by ``period_start``; to nowcast a
half starting on date ``c`` we train only on snapshot rows of halves that had
**fully ended before** ``c`` (``period_end < c``) — so a half's own (still
unreported) result never trains its predictor, and neither does any overlapping
half. One fit per cutoff predicts every snapshot of that cutoff's test halves.

Dual objective (quantile method): LightGBM with the native quantile (pinball)
objective is fit at τ = 0.1/0.25/0.5/0.75/0.9. Point = median; **P(down)** is read
from where 0 falls in the predicted quantiles; direction follows a cost-sensitive
threshold on P(down) (so a confident downside call overrides a mildly-positive
median — a *quantified* reversal), and reversal magnitude is the τ=0.25 downside
quantile. Per-snapshot metrics come from
:func:`abojani_insight.services.direction.directional_metrics_from_growth`,
pooled across tickers; a lead-time curve falls out of scoring each snapshot.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from abojani_insight.features.nowcast import (
    INFERENCE_FLAG,
    TARGET_PREFIX,
    SNAPSHOTS,
    feature_columns,
)

SUPPORTED_TARGETS = ("net_profit", "profit_before_tax")
POINT_METHODS = ("seasonal", "ridge", "lightgbm", "tabpfn")
QUANTILE_TAUS = (0.1, 0.25, 0.5, 0.75, 0.9)
_MIN_TRAIN = 60  # ≈10 prior halves × snapshots before a model is fit at a cutoff


# --------------------------------------------------------------------------- fit

def _pipeline(estimator):
    return Pipeline([
        ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
        ("scale", StandardScaler()),
        ("model", estimator),
    ])


def _fit_point(method: str, train: pd.DataFrame, ycol: str, cols: list[str]):
    """Fit a point-growth predictor; return a fn rows -> np.ndarray of g_hat."""
    if method == "seasonal":
        return None  # handled analytically from anchor features
    from abojani_insight.services.models import _estimator

    x = train[cols]
    y = train[ycol].to_numpy(dtype=float)
    pipe = _pipeline(_estimator(method))
    pipe.fit(x, y)
    return lambda rows: np.asarray(pipe.predict(rows[cols]), dtype=float)


def _fit_quantile(train: pd.DataFrame, ycol: str, cols: list[str]):
    """Fit one LightGBM per τ (native pinball). Return fn rows -> (taus, preds)."""
    from lightgbm import LGBMRegressor

    x = train[cols]
    y = train[ycol].to_numpy(dtype=float)
    models = {}
    for tau in QUANTILE_TAUS:
        pipe = _pipeline(LGBMRegressor(
            objective="quantile", alpha=tau,
            n_estimators=200, num_leaves=15, learning_rate=0.05,
            subsample=0.8, subsample_freq=1, min_child_samples=5, verbosity=-1,
        ))
        pipe.fit(x, y)
        models[tau] = pipe

    def predict(rows):
        preds = np.column_stack([
            np.asarray(models[tau].predict(rows[cols]), dtype=float)
            for tau in QUANTILE_TAUS
        ])
        # enforce monotone non-crossing quantiles row-wise
        preds = np.maximum.accumulate(preds, axis=1)
        return np.array(QUANTILE_TAUS), preds

    return predict


def _fit_tabpfn_quantile(train: pd.DataFrame, ycol: str, cols: list[str]):
    """Fit TabPFN and read its **native** predictive distribution as quantiles.

    Same dual-objective readout as :func:`_fit_quantile` (P(down) + downside τ=0.25),
    but the quantiles come from TabPFN's calibrated distribution rather than pinball-
    fit trees — the apples-to-apples test of whether the foundation model's native
    uncertainty beats the hand-fit one. TabPFN's ``predict(output_type="quantiles")``
    can't go through an sklearn ``Pipeline`` (it needs the kwarg), so we impute by hand.
    """
    from abojani_insight.services.models import _tabpfn_regressor

    imp = SimpleImputer(strategy="median", keep_empty_features=True)
    x = imp.fit_transform(train[cols])
    y = train[ycol].to_numpy(dtype=float)
    reg = _tabpfn_regressor()
    reg.fit(x, y)
    taus = list(QUANTILE_TAUS)

    def predict(rows):
        xte = imp.transform(rows[cols])
        q = reg.predict(xte, output_type="quantiles", quantiles=taus)
        qmat = np.column_stack([np.asarray(qi, dtype=float) for qi in q])
        qmat = np.maximum.accumulate(qmat, axis=1)
        return np.array(taus), qmat

    return predict


def _p_down(taus: np.ndarray, qs: np.ndarray) -> float:
    """P(growth < 0): linear-interpolate the quantile CDF at g = 0."""
    if np.all(qs >= 0):
        return 0.0
    if np.all(qs < 0):
        return 1.0
    # find bracketing quantiles around 0 and interpolate the τ (=CDF) at 0
    for k in range(1, len(qs)):
        if qs[k - 1] < 0 <= qs[k]:
            lo, hi = qs[k - 1], qs[k]
            frac = (0.0 - lo) / (hi - lo) if hi != lo else 0.0
            return float(taus[k - 1] + frac * (taus[k] - taus[k - 1]))
    return 0.5


# ---------------------------------------------------------------- walk-forward

def _seasonal_growth(rows: pd.DataFrame, target: str) -> np.ndarray:
    """Baseline g_hat = per-company seasonal mean growth, else prior growth, else 0."""
    seasonal = rows[f"{target}_seasonal_growth"].to_numpy(dtype=float)
    prior = rows[f"{target}_prior_growth"].to_numpy(dtype=float)
    out = np.where(np.isfinite(seasonal), seasonal, prior)
    return np.where(np.isfinite(out), out, 0.0)


def nowcast_backtest(
    target: str = "net_profit",
    method: str = "lightgbm",
    matrix: pd.DataFrame | None = None,
    snapshots: tuple[float, ...] = SNAPSHOTS,
    pdown_threshold: float = 0.35,
) -> dict:
    """Walk-forward nowcast backtest for one method/target.

    Returns ``{"method","target","by_snapshot": {frac: {**series_rows}},
    "metrics_by_snapshot": {frac: pooled_direction_metrics}}``. ``method`` is one
    of :data:`POINT_METHODS` or ``"lightgbm_quantile"``.
    """
    if target not in SUPPORTED_TARGETS:
        raise ValueError(f"Unsupported target {target!r}")

    if matrix is None:
        from abojani_insight.features.nowcast import load_nowcast_matrix
        matrix = load_nowcast_matrix(snapshots=snapshots)

    ycol = f"{TARGET_PREFIX}{target}_growth"
    lag1 = f"{target}_lag1"
    cols = feature_columns(matrix)

    hist = matrix[(~matrix[INFERENCE_FLAG]) & matrix[ycol].notna()
                  & np.isfinite(matrix[ycol])]
    cutoffs = sorted(hist["period_start"].unique())

    # series keyed by snapshot fraction -> ticker -> ordered list of points
    series: dict[float, dict[str, list[dict]]] = {f: {} for f in snapshots}
    is_quantile = method in ("lightgbm_quantile", "tabpfn_quantile")

    for c in cutoffs:
        train = hist[hist["period_end"] < c]
        if len(train) < _MIN_TRAIN:
            continue
        test = hist[hist["period_start"] == c]
        if test.empty:
            continue

        extras: list[dict] = [{}] * len(test)
        if method == "seasonal":
            g_used = _seasonal_growth(test, target)
        elif is_quantile:
            fit = _fit_quantile if method == "lightgbm_quantile" else _fit_tabpfn_quantile
            predict = fit(train, ycol, cols)
            taus, qmat = predict(test)
            med = qmat[:, list(QUANTILE_TAUS).index(0.5)]
            q25 = qmat[:, list(QUANTILE_TAUS).index(0.25)]
            pdown = np.array([_p_down(taus, qmat[r]) for r in range(qmat.shape[0])])
            # cost-sensitive: a confident down call overrides a mild-positive median.
            # threshold tuned on the direction metric (sweep in directional_results.md
            # §Step 2): 0.5 is too conservative (median up-biased → downs rarely fire);
            # ~0.30 maximizes reversal-recall, 0.35 keeps overall accuracy highest.
            g_used = np.where(pdown >= pdown_threshold, np.minimum(med, q25), med)
            # keep the raw distribution per point so a threshold sweep needs no refit
            extras = [{"g_median": float(med[r]), "g_q25": float(q25[r]),
                       "pdown": float(pdown[r])} for r in range(len(med))]
        else:
            predict = _fit_point(method, train, ycol, cols)
            g_used = predict(test)

        for g_pred, extra, (_, row) in zip(g_used, extras, test.iterrows()):
            frac = float(row["elapsed_fraction"])
            if frac not in series:
                continue
            series[frac].setdefault(str(row["ticker"]), []).append({
                "period_end": str(row["period_end"]),
                "g_actual": float(row[ycol]),
                "g_pred": float(g_pred),
                **extra,
            })

    from abojani_insight.services.direction import (
        directional_metrics_from_growth,
        pool_counts,
    )

    metrics_by_snapshot: dict[float, dict] = {}
    for frac, by_ticker in series.items():
        per_ticker = []
        for pts in by_ticker.values():
            pts.sort(key=lambda r: r["period_end"])
            per_ticker.append(directional_metrics_from_growth(pts))
        metrics_by_snapshot[frac] = pool_counts(per_ticker) if per_ticker else None

    return {
        "method": method,
        "target": target,
        "by_snapshot": series,
        "metrics_by_snapshot": metrics_by_snapshot,
    }


def rescore_quantile(result: dict, frac: float, pdown_threshold: float) -> dict:
    """Re-score a quantile backtest at a different P(down) threshold — no refit.

    Uses the per-point ``g_median`` / ``g_q25`` / ``pdown`` stored by
    :func:`nowcast_backtest` for quantile methods, so a threshold sweep costs
    nothing beyond the one fitted run.
    """
    from abojani_insight.services.direction import (
        directional_metrics_from_growth,
        pool_counts,
    )

    by_ticker = result["by_snapshot"].get(frac, {})
    per_ticker = []
    for pts in by_ticker.values():
        rescored = []
        for p in sorted(pts, key=lambda r: r["period_end"]):
            if "pdown" not in p:
                raise ValueError("rescore_quantile needs a quantile-method result")
            g = min(p["g_median"], p["g_q25"]) if p["pdown"] >= pdown_threshold else p["g_median"]
            rescored.append({"period_end": p["period_end"],
                             "g_actual": p["g_actual"], "g_pred": g})
        per_ticker.append(directional_metrics_from_growth(rescored))
    return pool_counts(per_ticker) if per_ticker else None


__all__ = ["nowcast_backtest", "rescore_quantile", "POINT_METHODS", "SUPPORTED_TARGETS"]
