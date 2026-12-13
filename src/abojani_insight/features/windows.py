"""Pure window-aggregation helpers for the half-year feature builder.

Each function takes a daily DataFrame and a value column and returns a scalar
feature over the rows it is given. They are deliberately free of any DB or
schema knowledge so they can be unit-tested with tiny in-memory frames and
reused across every daily source (FX, equities, indices, policy rates).

Convention: pass a frame already restricted to one series (one FX pair, one
ticker, one policy series, ...). Use :func:`window_slice` first to clip to the
reporting window and sort by date.
"""

from __future__ import annotations

import pandas as pd


def window_slice(
    df: pd.DataFrame, start: str, end: str, date_col: str = "date"
) -> pd.DataFrame:
    """Rows with ``start <= date <= end`` (inclusive), sorted ascending.

    Dates are ISO ``YYYY-MM-DD`` strings, which sort lexicographically, so we
    compare as strings and avoid any timezone/parse surprises.
    """
    if df.empty:
        return df
    dates = df[date_col].astype(str)
    mask = (dates >= start) & (dates <= end)
    return df.loc[mask].sort_values(date_col)


def _numeric(df: pd.DataFrame, value_col: str) -> pd.Series:
    return pd.to_numeric(df[value_col], errors="coerce").dropna()


def mean_level(df: pd.DataFrame, value_col: str) -> float:
    """Mean of the (numeric) values in the window; NaN if none."""
    values = _numeric(df, value_col)
    return float(values.mean()) if not values.empty else float("nan")


def cumulative_return(df: pd.DataFrame, value_col: str) -> float:
    """``last / first - 1`` over the window; NaN if <2 points or first == 0."""
    values = _numeric(df, value_col)
    if len(values) < 2:
        return float("nan")
    first = float(values.iloc[0])
    last = float(values.iloc[-1])
    if first == 0:
        return float("nan")
    return last / first - 1.0


def volatility(df: pd.DataFrame, value_col: str) -> float:
    """Std (population) of day-over-day pct changes; NaN if <2 points."""
    values = _numeric(df, value_col)
    if len(values) < 2:
        return float("nan")
    returns = values.pct_change().dropna()
    if returns.empty:
        return float("nan")
    return float(returns.std(ddof=0))


def level_and_change(df: pd.DataFrame, value_col: str) -> tuple[float, float]:
    """End-of-window level and (last - first) change; NaN where unavailable.

    For slow-moving policy/macro series we want the prevailing level at the end
    of the reporting window and how much it moved across the window.
    """
    values = _numeric(df, value_col)
    if values.empty:
        return float("nan"), float("nan")
    last = float(values.iloc[-1])
    if len(values) < 2:
        return last, float("nan")
    return last, last - float(values.iloc[0])


def mean_or_nan(df: pd.DataFrame, value_col: str) -> float:
    """Alias kept explicit for volume-style means (same as :func:`mean_level`)."""
    return mean_level(df, value_col)


_NAN = float("nan")

# Shape/timing feature keys produced by :func:`shape_timing_features`, in order.
SHAPE_TIMING_KEYS = (
    "std_level",  # StdDev_E_Past_6M: dispersion of the level over the window
    "max_minus_start",  # Max_E_Minus_Start: how far above the open the peak ran
    "min_minus_start",  # Min_E_Minus_Start: how far below the open the trough ran
    "end_minus_max",  # End_E_Minus_Max: pullback from the peak by period-end (<= 0)
    "end_minus_min",  # End_E_Minus_Min: recovery above the trough by period-end (>= 0)
    "days_end_minus_max",  # Days_End_Minus_Max: days from the peak to period-end
    "days_end_minus_min",  # Days_End_Minus_Min: days from the trough to period-end
)


def shape_timing_features(
    df: pd.DataFrame, value_col: str, date_col: str = "date"
) -> dict[str, float]:
    """Path-and-timing aggregates over the window (ported from the original
    Safaricom FX engineering: level dispersion, peak/trough displacement from the
    open, pullback from the extremes at period-end, and how many days before
    period-end the peak/trough occurred).

    Expects a frame already clipped to the window (use :func:`window_slice`).
    Returns NaN for every key when the window is empty, so callers get a stable
    column set regardless of coverage.
    """
    keys = SHAPE_TIMING_KEYS
    sub = df.dropna(subset=[value_col]) if not df.empty else df
    values = pd.to_numeric(sub[value_col], errors="coerce") if not sub.empty else pd.Series(dtype=float)
    values = values.dropna()
    if values.empty:
        return {k: _NAN for k in keys}

    start = float(values.iloc[0])
    end = float(values.iloc[-1])
    v_max = float(values.max())
    v_min = float(values.min())
    pos_max = int(values.to_numpy().argmax())
    pos_min = int(values.to_numpy().argmin())

    dates = pd.to_datetime(sub[date_col].astype(str), errors="coerce").reset_index(drop=True)
    end_date = dates.iloc[-1]
    date_max = dates.iloc[pos_max]
    date_min = dates.iloc[pos_min]

    def _days(a: pd.Timestamp, b: pd.Timestamp) -> float:
        if pd.isna(a) or pd.isna(b):
            return _NAN
        return float((a - b).days)

    return {
        "std_level": float(values.std(ddof=0)),
        "max_minus_start": v_max - start,
        "min_minus_start": v_min - start,
        "end_minus_max": end - v_max,
        "end_minus_min": end - v_min,
        "days_end_minus_max": _days(end_date, date_max),
        "days_end_minus_min": _days(end_date, date_min),
    }


__all__ = [
    "window_slice",
    "mean_level",
    "cumulative_return",
    "volatility",
    "level_and_change",
    "mean_or_nan",
    "shape_timing_features",
    "SHAPE_TIMING_KEYS",
]
