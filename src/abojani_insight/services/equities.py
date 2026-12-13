from __future__ import annotations

import pandas as pd

from abojani_insight.db import get_conn


def equities_signals(ticker: str, window_days: int) -> dict:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT date, close, volume FROM equities_prices_daily
            WHERE ticker = ?
            ORDER BY date ASC
            """,
            (ticker.upper(),),
        ).fetchall()

    if not rows:
        return {"ticker": ticker.upper(), "data": None}

    df = pd.DataFrame(rows, columns=["date", "close", "volume"])
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df = df.dropna(subset=["close"]).tail(window_days)

    if df.empty:
        return {"ticker": ticker.upper(), "data": None}

    returns = df["close"].pct_change().dropna()
    vol_30d = float(returns.tail(30).std(ddof=0)) if not returns.empty else 0.0
    momentum_20d = float(returns.tail(20).sum()) if not returns.empty else 0.0

    return {
        "ticker": ticker.upper(),
        "data": {
            "as_of": df["date"].iloc[-1],
            "close": float(df["close"].iloc[-1]),
            "vol_30d": vol_30d,
            "momentum_20d": momentum_20d,
            "window_days": window_days,
        },
    }
