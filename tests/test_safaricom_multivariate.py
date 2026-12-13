from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from abojani_insight.services.safaricom_multivariate import (
    SUR_FX,
    TARGETS,
    extract_fx_features,
    fit_sur,
    predict_sur,
)


def test_fx_features_match_hand_computed() -> None:
    """6-month-window FX aggregates on a tiny daily series match by hand."""
    dates = pd.date_range("2020-04-01", "2020-09-30", freq="D")
    # Rising then dipping rate so max is before the end.
    rate = np.concatenate([
        np.linspace(100.0, 110.0, len(dates) - 10),  # rise to 110 (the max)
        np.linspace(110.0, 108.0, 10),               # dip to 108 at the end
    ])
    fx = pd.DataFrame({"Exchange_Rate": rate}, index=dates)

    end = pd.Timestamp("2020-09-30")
    feats = extract_fx_features(fx, [end])
    row = feats.loc[end]

    window = fx["Exchange_Rate"]
    assert row["Mean_E_Past_6M"] == pytest.approx(window.mean())
    assert row["StdDev_E_Past_6M"] == pytest.approx(window.std())
    assert row["End_E_Minus_Start"] == pytest.approx(window.iloc[-1] - window.iloc[0])
    assert row["Max_E_Minus_Start"] == pytest.approx(window.max() - window.iloc[0])
    assert row["End_E_Minus_Max"] == pytest.approx(window.iloc[-1] - window.max())
    assert row["End_E_Minus_Max"] < 0  # ended below the peak


def test_fx_features_skip_empty_window() -> None:
    dates = pd.date_range("2019-01-01", "2019-03-31", freq="D")
    fx = pd.DataFrame({"Exchange_Rate": np.full(len(dates), 100.0)}, index=dates)
    # Window for this end date has no overlapping FX data → row of NaNs.
    feats = extract_fx_features(fx, [pd.Timestamp("2025-09-30")])
    assert feats.iloc[0].isna().all()


def _toy_panel(n: int = 30) -> pd.DataFrame:
    rng = np.random.default_rng(3)
    idx = pd.date_range("2016-09-30", periods=n, freq="YE-SEP")
    mean_e = np.linspace(100, 150, n) + rng.normal(scale=1.0, size=n)
    net_chg = rng.normal(scale=0.5, size=n)
    rev = 1000 + 5 * mean_e + rng.normal(scale=5.0, size=n)
    prof = 0.2 * rev + 3 * net_chg + rng.normal(scale=2.0, size=n)
    df = pd.DataFrame(
        {"TotalRev": rev, "SharesRev": prof,
         "Mean_E_Past_6M": mean_e, "End_E_Minus_Start": net_chg},
        index=idx,
    )
    df["Rev_L1"] = df["TotalRev"].shift(1)
    return df


def test_sur_predicts_two_targets_in_order() -> None:
    df = _toy_panel()
    fit = fit_sur(df)
    next_exog = df[list(SUR_FX)].iloc[-1]
    out = predict_sur(fit, next_exog, last_rev=float(df["TotalRev"].iloc[-1]))
    assert set(out) == set(TARGETS)
    assert np.isfinite(out["TotalRev"]) and np.isfinite(out["SharesRev"])
    # Recursive structure: profit scales with revenue (~0.2×) → smaller.
    assert out["SharesRev"] < out["TotalRev"]
