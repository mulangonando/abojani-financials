from __future__ import annotations

import numpy as np
import pytest

from abojani_insight.services.structural_baselines import (
    SharedRegimeMarkovRegression,
    varx_next_level,
)


def test_srmr_loglik_non_decreasing_and_recovers_slopes() -> None:
    """Two-regime series with distinct slopes: EM loglik must not decrease and
    the per-regime coefficients must recover the planted slopes."""
    rng = np.random.default_rng(0)
    T = 300
    x = rng.normal(size=T)
    X = np.column_stack([np.ones(T), x])

    # Regime blocks: regime 0 slope +4, regime 1 slope -3 (shared intercept 0).
    slopes = np.where(np.arange(T) % 100 < 50, 4.0, -3.0)
    y = slopes * x + rng.normal(scale=0.1, size=T)

    srmr = SharedRegimeMarkovRegression(K=2, random_state=0).fit(y.reshape(-1, 1), X)

    hist = srmr.loglik_history_
    assert len(hist) >= 2
    diffs = np.diff(hist)
    assert np.all(diffs > -1e-6)  # monotone up to numerical tolerance

    recovered = sorted(float(b[1, 0]) for b in srmr.reg_params_)  # slope coeff
    assert recovered[0] == pytest.approx(-3.0, abs=0.5)
    assert recovered[1] == pytest.approx(4.0, abs=0.5)


def test_srmr_prediction_is_bounded_on_extrapolation() -> None:
    """Regularization keeps predictions finite even for far-out-of-sample X."""
    rng = np.random.default_rng(1)
    T = 120
    x = rng.normal(size=T)
    X = np.column_stack([np.ones(T), x])
    y = 2.0 * x + rng.normal(scale=0.1, size=T)
    srmr = SharedRegimeMarkovRegression(K=2, random_state=1).fit(y.reshape(-1, 1), X)

    far = np.array([[1.0, 50.0]])  # 50 std out
    pred = srmr.predict(far)
    assert np.all(np.isfinite(pred))
    assert abs(float(pred.ravel()[0])) < 1e4


def test_varx_one_step_on_ar1_plus_exog() -> None:
    """One-step VARX forecast on a known AR(1)+exog series is finite and in range."""
    rng = np.random.default_rng(2)
    n = 40
    exog = np.cumsum(rng.normal(size=n)).reshape(-1, 1)
    levels = [100.0]
    for t in range(1, n):
        levels.append(0.7 * levels[-1] + 0.5 * exog[t, 0] + 30 + rng.normal(scale=1.0))
    next_exog = exog[-1]

    out = varx_next_level(levels, exog, next_exog)
    assert out is not None
    assert np.isfinite(out)
    # Forecast should sit within a sane band of the observed range.
    assert min(levels) - 50 < out < max(levels) + 50


def test_varx_returns_none_on_too_short_history() -> None:
    assert varx_next_level([1.0, 2.0, 3.0], np.zeros((3, 1)), np.zeros(1)) is None
