"""Drift / seasonal-naive baselines for half-year P&L (the registered benchmark).

Flat repeat-last predicts "no change", but ~74% of half-years grow (median
+11%), so repeat-last is biased low and has ~0% direction accuracy. The drift
baseline predicts the last reported level grown by the company's own typical
half-over-half growth — the benchmark every model must beat (``technical.md``
Baseline B; ``modeling_specification.md`` registers a seasonal-naive baseline
alongside repeat-last).

Pure functions over a list of levels (oldest→newest); no DB access.
"""

from __future__ import annotations

import numpy as np


def half_growths(levels: list[float]) -> list[float]:
    """Consecutive half-over-half growth rates ``v[k]/v[k-1] - 1``.

    Skips pairs where the prior level is zero/None (growth undefined).
    """
    out: list[float] = []
    for prev, cur in zip(levels, levels[1:]):
        if prev is None or cur is None or prev == 0:
            continue
        out.append(cur / prev - 1.0)
    return out


def yoy_growths(levels: list[float]) -> list[float]:
    """Year-over-year growth rates ``v[k]/v[k-2] - 1`` (two halves apart)."""
    out: list[float] = []
    for base, cur in zip(levels, levels[2:]):
        if base is None or cur is None or base == 0:
            continue
        out.append(cur / base - 1.0)
    return out


def _median(values: list[float]) -> float | None:
    return float(np.median(values)) if values else None


def drift_next_level(
    levels: list[float],
    pooled_growth: float,
    min_hist: int = 4,
    seasonal_weight: float = 0.0,
) -> float | None:
    """Predict the next half-year level from the company's history.

    Blend of a sequential and a seasonal estimate:

    * sequential = ``levels[-1] * (1 + g_half)`` where ``g_half`` is the median
      of this company's half-over-half growths if there are at least
      ``min_hist`` of them, else ``pooled_growth`` (the panel-wide median).
    * seasonal = ``levels[-2] * (1 + g_yoy)`` — the same-half-last-year level
      grown by the company's median YoY growth (used only when available).

    ``seasonal_weight`` (default 0.0) weights the seasonal term. On the current
    panel the seasonal term degrades accuracy, so the default is pure
    sequential; the parameter keeps the blend available if future data helps.
    Returns None if there is no usable last level.
    """
    if not levels or levels[-1] is None:
        return None

    g_half = _median(half_growths(levels))
    if g_half is None or len(half_growths(levels)) < min_hist:
        g_half = pooled_growth
    sequential = levels[-1] * (1.0 + g_half)

    if seasonal_weight <= 0.0 or len(levels) < 2 or levels[-2] is None:
        return sequential

    g_yoy = _median(yoy_growths(levels))
    if g_yoy is None:
        g_yoy = (1.0 + g_half) ** 2 - 1.0  # compound two halves as a fallback
    seasonal = levels[-2] * (1.0 + g_yoy)
    return (1.0 - seasonal_weight) * sequential + seasonal_weight * seasonal


def growth_dispersion(levels: list[float], pooled_std: float) -> float:
    """Spread for the prediction interval: std of growths × last level.

    Falls back to ``pooled_std`` (a panel-wide growth std) when the company has
    too little history to estimate its own.
    """
    if not levels or levels[-1] is None:
        return 0.0
    growths = half_growths(levels)
    std = float(np.std(growths, ddof=0)) if len(growths) >= 2 else pooled_std
    return abs(levels[-1]) * std


def pooled_median_growth(all_levels: list[list[float]]) -> float:
    """Panel-wide median half-over-half growth across every company's history."""
    pooled: list[float] = []
    for levels in all_levels:
        pooled.extend(half_growths(levels))
    med = _median(pooled)
    return med if med is not None else 0.0
