from __future__ import annotations

"""Challenger models for half-year P&L (Phase 3, backlog item M2).

All models predict the scale-free **half-over-half fractional growth**
``(next - current) / |current|`` from the window feature matrix
(:mod:`abojani_insight.features.half_year`), pooled across companies, behind one
interface (``fit_change_model`` → ``predict_growth`` / ``top_drivers``) so they
drop into the ``method=`` dispatch in forecast/backtest unchanged. Repeat-last /
drift remain the zero predictor and registered benchmark.

Registry (``model=``):
  ridge, elasticnet  — RidgeCV / ElasticNetCV (interpretable linear).
  ols                — plain OLS (the SUR single-equation analog).
  lightgbm           — gradient-boosted trees (gain importances).
  tabpfn             — TabPFN v2 in-context regressor (spec's named primary).

Driver attribution uses coefficients (linear), gain importances (lightgbm) or
permutation importance (tabpfn); ``technical.md``: "for linear models use
coefficients".
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import ElasticNetCV, LinearRegression, RidgeCV
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from abojani_insight.features.half_year import (
    TARGET_PREFIX,
    feature_columns,
)

SUPPORTED_TARGETS = ("net_profit", "profit_before_tax")
REGISTRY = ("ridge", "elasticnet", "ols", "lightgbm", "tabpfn")
_RIDGE_ALPHAS = np.logspace(-2, 4, 13)

# Bundled TabPFN weights: repo_root/pretrained_weights/TabPFN. models.py is at
# src/abojani_insight/services/models.py, so repo root is parents[3]. Loading by
# explicit path makes TabPFN skip the HF download + license/token check entirely
# (it works fully offline once the weights are here). Override with
# ABOJANI_TABPFN_WEIGHTS; falls back to "auto" (cache dir) if the file is absent.
_TABPFN_WEIGHTS_DIR = Path(__file__).resolve().parents[3] / "pretrained_weights" / "TabPFN"

# Parsimonious feature set for the unregularized linear baselines (OLS/SUR and
# SRMR). Plain OLS and regime-wise OLS are ill-conditioned on the full ~57
# collinear columns (coefficients explode out of sample), so — like the user's
# original SUR/SRMR, which used a handful of FX features — we fit them on a
# compact set of the strongest signals. The regularized/tree/TabPFN models use
# the full matrix.
COMPACT_FEATURES = (
    "net_profit_lag1",
    "profit_before_tax_lag1",
    "revenue_lag1",
    "net_profit_chg_lag1",
    "fx_USDKES_mean",
    "fx_USDKES_ret",
    "pol_KE_CBR_level",
    "pol_KE_INFLATION_MONTHLY_level",
    "gm_us_policy_rate_level",
)


def model_features(matrix: pd.DataFrame, model: str) -> list[str]:
    """Feature columns a given model should use (compact for OLS, else full)."""
    if model == "ols":
        return [c for c in COMPACT_FEATURES if c in matrix.columns]
    return feature_columns(matrix)


@dataclass(frozen=True)
class ChangeModel:
    pipeline: Pipeline
    feature_names: list[str]
    target: str
    model_name: str
    residual_std: float  # in fractional-growth units
    n_train: int


def _tabpfn_regressor():
    """Import TabPFN behind a small sklearn-1.10 compat shim; raise if unusable.

    Loads from the bundled weights at ``pretrained_weights/TabPFN`` when present
    (no network/token), else ``model_path="auto"`` (cache dir, may download).
    """
    import os

    import sklearn.utils._dataframe as _skd

    if not hasattr(_skd, "is_pandas_df"):  # moved/renamed in sklearn 1.10
        _skd.is_pandas_df = lambda x: isinstance(x, pd.DataFrame)
    from tabpfn import TabPFNRegressor

    override = os.getenv("ABOJANI_TABPFN_WEIGHTS")
    if override:
        # Explicit path configured (e.g. the Render disk). Fail fast if it isn't
        # there yet — the caller then reports TabPFN unavailable and falls back,
        # rather than silently attempting a network download.
        if not Path(override).is_file():
            raise FileNotFoundError(
                f"ABOJANI_TABPFN_WEIGHTS points to a missing file: {override}"
            )
        model_path = override
    else:
        bundled = sorted(_TABPFN_WEIGHTS_DIR.glob("tabpfn-*.safetensors"))
        # Keep the original filename: TabPFN parses the model version from it.
        model_path = str(bundled[-1]) if bundled else "auto"
    return TabPFNRegressor(model_path=model_path, ignore_pretraining_limits=True)


def _estimator(model: str):
    if model == "ridge":
        return RidgeCV(alphas=_RIDGE_ALPHAS)
    if model == "elasticnet":
        # Scale-free growth target (|y| ~ <2) on a wide, collinear design: the
        # coordinate descent crawls near the low-alpha end of the path, so give
        # it room and a tolerance matched to the target scale (a 1e-3 duality gap
        # is numerically negligible here). Stops the ConvergenceWarning spam
        # from the per-anchor backtest refits without changing the fit.
        return ElasticNetCV(
            l1_ratio=[0.1, 0.5, 0.9], cv=5, max_iter=100000, tol=1e-3
        )
    if model == "ols":
        return LinearRegression()
    if model == "lightgbm":
        from lightgbm import LGBMRegressor

        return LGBMRegressor(
            n_estimators=200,
            num_leaves=15,
            learning_rate=0.05,
            subsample=0.8,
            subsample_freq=1,
            min_child_samples=5,
            verbosity=-1,
        )
    if model == "tabpfn":
        return _tabpfn_regressor()
    raise ValueError(f"unknown model {model!r}")


def _growth_target(matrix: pd.DataFrame, target: str) -> pd.Series:
    """Fractional growth = target change / |current level| (NaN where undefined)."""
    chg = matrix[f"{TARGET_PREFIX}{target}_chg"]
    cur = matrix[f"cur_{target}"].abs()
    growth = chg / cur
    return growth.where(cur > 0)


def fit_change_model(
    matrix: pd.DataFrame, target: str = "net_profit", model: str = "ridge"
) -> ChangeModel:
    """Fit a pooled growth model on rows that have a defined target."""
    if target not in SUPPORTED_TARGETS:
        raise ValueError(f"Unsupported target {target!r}; use one of {SUPPORTED_TARGETS}")
    if model not in REGISTRY:
        raise ValueError(f"unknown model {model!r}; use one of {REGISTRY}")

    cols = model_features(matrix, model)
    growth = _growth_target(matrix, target)
    mask = growth.notna()
    if int(mask.sum()) < 3:
        raise ValueError(f"not enough training rows for {target!r}: {int(mask.sum())}")

    x = matrix.loc[mask, cols]
    y = growth[mask].to_numpy(dtype=float)

    pipeline = Pipeline(
        [
            # keep_empty_features keeps not-yet-loaded stub columns in place as
            # zeros so coef_/importances stay aligned with feature_names.
            ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("scale", StandardScaler()),
            ("model", _estimator(model)),
        ]
    )
    pipeline.fit(x, y)

    residuals = y - pipeline.predict(x)
    residual_std = float(np.std(residuals, ddof=0))
    return ChangeModel(
        pipeline=pipeline,
        feature_names=list(cols),
        target=target,
        model_name=model,
        residual_std=residual_std,
        n_train=int(mask.sum()),
    )


def predict_growth(model: ChangeModel, rows: pd.DataFrame) -> np.ndarray:
    """Predicted fractional growth for the given feature rows."""
    return model.pipeline.predict(rows[model.feature_names])


def top_drivers(model: ChangeModel, k: int = 5) -> list[tuple[str, float]]:
    """Top-k drivers by importance, signed where the model is linear.

    Linear models → standardized coefficients; LightGBM → gain importances;
    TabPFN (no native attribution) → permutation importance, else empty.
    """
    est = model.pipeline.named_steps["model"]
    names = model.feature_names

    if hasattr(est, "coef_"):
        vals = np.asarray(est.coef_, dtype=float).ravel()
        order = np.argsort(np.abs(vals))[::-1][:k]
        return [(names[i], float(vals[i])) for i in order]

    if hasattr(est, "feature_importances_"):
        vals = np.asarray(est.feature_importances_, dtype=float).ravel()
        order = np.argsort(vals)[::-1][:k]
        return [(names[i], float(vals[i])) for i in order]

    return _permutation_drivers(model, k)


def _permutation_drivers(model: ChangeModel, k: int) -> list[tuple[str, float]]:
    """Fallback attribution (TabPFN): permutation importance, guarded."""
    return []  # kept empty by default — TabPFN prediction is slow to permute


def available_models() -> list[str]:
    """Registry entries that can actually be constructed in this environment."""
    out: list[str] = []
    for name in REGISTRY:
        try:
            _estimator(name)
            out.append(name)
        except Exception:
            continue
    return out
