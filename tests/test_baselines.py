from __future__ import annotations

from abojani_insight.services.baselines import (
    drift_next_level,
    half_growths,
    pooled_median_growth,
    yoy_growths,
)


def test_half_growths_skips_zero_denominator() -> None:
    g = half_growths([100.0, 110.0, 121.0])
    assert len(g) == 2
    assert all(abs(x - 0.1) < 1e-9 for x in g)
    # a zero prior level is skipped (growth undefined)
    assert half_growths([0.0, 50.0, 100.0]) == [1.0]  # only 50->100


def test_yoy_growths() -> None:
    # v[k]/v[k-2]-1: 121/100-1, 133.1/110-1
    out = yoy_growths([100.0, 110.0, 121.0, 133.1])
    assert abs(out[0] - 0.21) < 1e-9
    assert abs(out[1] - 0.21) < 1e-9


def test_drift_uses_company_median_when_enough_history() -> None:
    # 4 growths of +10% → median 0.10; grows the last level by 10%.
    levels = [100.0, 110.0, 121.0, 133.1, 146.41]
    assert abs(drift_next_level(levels, pooled_growth=0.5, min_hist=4) - 161.051) < 1e-6


def test_drift_falls_back_to_pooled_when_short_history() -> None:
    # Only 1 growth (<min_hist) → uses pooled_growth of 0.20.
    assert abs(drift_next_level([100.0, 110.0], pooled_growth=0.20, min_hist=4) - 132.0) < 1e-9


def test_drift_seasonal_blend() -> None:
    # levels: g_half median = 0.10; sequential = 146.41*1.1 = 161.051.
    # seasonal base = levels[-2] = 133.1; g_yoy median = 0.21 → 133.1*1.21 = 161.051.
    levels = [100.0, 110.0, 121.0, 133.1, 146.41]
    blended = drift_next_level(levels, pooled_growth=0.0, min_hist=4, seasonal_weight=0.5)
    assert abs(blended - 161.051) < 1e-6  # both legs agree here


def test_pooled_median_growth() -> None:
    # growths: [0.1,0.1] and [0.2] → median of [0.1,0.1,0.2] = 0.1
    assert abs(pooled_median_growth([[100.0, 110.0, 121.0], [100.0, 120.0]]) - 0.1) < 1e-9
