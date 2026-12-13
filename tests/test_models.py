from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from abojani_insight.services.models import (
    available_models,
    fit_change_model,
    model_features,
    predict_growth,
    top_drivers,
)


def _synthetic_matrix(n: int = 60) -> pd.DataFrame:
    """Matrix whose growth target is a known linear combo of f1, f2 (f3 noise).

    Growth = change / |cur|. With cur fixed at 100, set change = 100*(3*f1-2*f2)
    so the model should recover growth = 3*f1 - 2*f2.
    """
    rng = np.random.default_rng(42)
    f1 = rng.normal(size=n)
    f2 = rng.normal(size=n)
    f3 = rng.normal(size=n)
    cur = 100.0
    growth = 3.0 * f1 - 2.0 * f2  # f3 has zero weight
    return pd.DataFrame(
        {
            "ticker": ["T"] * n,
            "period_start": ["2015-01-01"] * n,
            "period_end": ["2015-06-30"] * n,
            "period_index": range(n),
            "target_period_end": ["2015-12-31"] * n,
            "is_inference": [False] * n,
            "cur_net_profit": [cur] * n,
            "f1": f1,
            "f2": f2,
            "f3": f3,
            "target_net_profit_chg": growth * cur,
        }
    )


def test_ridge_recovers_signal_and_ranks_drivers() -> None:
    matrix = _synthetic_matrix()
    model = fit_change_model(matrix, target="net_profit", model="ridge")

    # Near-perfect fit on a noiseless linear growth target.
    preds = predict_growth(model, matrix)
    truth = matrix["target_net_profit_chg"].to_numpy() / matrix["cur_net_profit"].to_numpy()
    mae = float(np.mean(np.abs(preds - truth)))
    assert mae < 0.05

    # f1 and f2 are the real drivers; f1 (coef 3) outranks f2 (coef -2).
    drivers = top_drivers(model, k=2)
    names = [name for name, _ in drivers]
    assert set(names) == {"f1", "f2"}
    assert names[0] == "f1"

    assert np.isfinite(model.residual_std)
    assert model.n_train == len(matrix)


def test_zero_or_nan_anchor_rows_excluded_from_training() -> None:
    matrix = _synthetic_matrix(n=40)
    # 3 rows with a zero anchor and 2 with a NaN target → all undefined growth.
    matrix.loc[matrix.index[-3:], "cur_net_profit"] = 0.0
    matrix.loc[matrix.index[-5:-3], "target_net_profit_chg"] = np.nan
    model = fit_change_model(matrix, target="net_profit", model="ridge")
    assert model.n_train == 35  # 40 - 3 zero-anchor - 2 nan-target


def _compact_matrix(n: int = 80) -> pd.DataFrame:
    """Like _synthetic_matrix but with two drivers named from COMPACT_FEATURES,
    so the parsimonious OLS path has real signal columns to fit."""
    rng = np.random.default_rng(7)
    a = rng.normal(size=n)  # net_profit_lag1
    b = rng.normal(size=n)  # revenue_lag1
    cur = 100.0
    growth = 3.0 * a - 2.0 * b
    return pd.DataFrame(
        {
            "ticker": ["T"] * n,
            "period_start": ["2015-01-01"] * n,
            "period_end": ["2015-06-30"] * n,
            "period_index": range(n),
            "target_period_end": ["2015-12-31"] * n,
            "is_inference": [False] * n,
            "cur_net_profit": [cur] * n,
            "net_profit_lag1": a,
            "revenue_lag1": b,
            "target_net_profit_chg": growth * cur,
        }
    )


def test_ols_uses_compact_features_and_recovers_signal() -> None:
    matrix = _compact_matrix()
    # OLS is restricted to the compact set, not the full feature_columns.
    assert model_features(matrix, "ols") == ["net_profit_lag1", "revenue_lag1"]
    assert "revenue_lag1" in model_features(matrix, "lightgbm")  # full set for others

    model = fit_change_model(matrix, target="net_profit", model="ols")
    preds = predict_growth(model, matrix)
    truth = matrix["target_net_profit_chg"].to_numpy() / 100.0
    assert float(np.mean(np.abs(preds - truth))) < 0.05

    drivers = top_drivers(model, k=2)
    names = [n for n, _ in drivers]
    assert names[0] == "net_profit_lag1"  # |coef 3| > |coef -2|
    assert dict(drivers)["revenue_lag1"] < 0  # signed coefficient


def test_lightgbm_recovers_signal_and_importances_are_nonnegative() -> None:
    matrix = _synthetic_matrix(n=200)
    model = fit_change_model(matrix, target="net_profit", model="lightgbm")

    preds = predict_growth(model, matrix)
    truth = matrix["target_net_profit_chg"].to_numpy() / matrix["cur_net_profit"].to_numpy()
    # Trees don't fit a linear target perfectly, but should track it well.
    assert float(np.corrcoef(preds, truth)[0, 1]) > 0.9

    drivers = top_drivers(model, k=3)
    vals = [v for _, v in drivers]
    assert all(v >= 0 for v in vals)  # gain importances, not signed
    top_two = {n for n, _ in drivers[:2]}
    assert top_two == {"f1", "f2"}  # f3 (noise) ranks last


def test_top_drivers_kind_differs_by_model() -> None:
    matrix = _synthetic_matrix(n=120)
    ridge_drv = dict(top_drivers(fit_change_model(matrix, model="ridge")))
    lgbm_drv = dict(top_drivers(fit_change_model(matrix, model="lightgbm")))
    # Ridge coefficients are signed (f2 has a negative true weight).
    assert ridge_drv["f2"] < 0
    # LightGBM importances are non-negative.
    assert all(v >= 0 for v in lgbm_drv.values())


@pytest.mark.skipif("tabpfn" not in available_models(),
                    reason="TabPFN cannot be constructed (import failed)")
def test_tabpfn_predicts_when_available() -> None:
    matrix = _synthetic_matrix(n=40)
    try:
        model = fit_change_model(matrix, target="net_profit", model="tabpfn")
    except Exception as exc:  # license/weights/token not available in this env
        pytest.skip(f"TabPFN fit unavailable: {type(exc).__name__}")
    preds = predict_growth(model, matrix)
    assert preds.shape[0] == len(matrix)
    assert np.all(np.isfinite(preds))
