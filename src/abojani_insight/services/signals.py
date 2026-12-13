from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from abojani_insight.db import get_conn


def fx_signals(pair: str, window_days: int) -> dict:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT date, rate FROM fx_rates_daily
            WHERE pair = ?
            ORDER BY date ASC
            """,
            (pair.upper(),),
        ).fetchall()

    if not rows:
        return {"pair": pair.upper(), "data": None}

    df = pd.DataFrame(rows, columns=["date", "rate"])
    df["rate"] = pd.to_numeric(df["rate"], errors="coerce")
    df = df.dropna(subset=["rate"]).tail(window_days)

    if df.empty:
        return {"pair": pair.upper(), "data": None}

    returns = df["rate"].pct_change().dropna()
    vol_30d = float(returns.tail(30).std(ddof=0)) if not returns.empty else 0.0
    ma7 = float(df["rate"].tail(7).mean())
    ma30 = float(df["rate"].tail(30).mean())
    trend = "up" if ma7 >= ma30 else "down"

    return {
        "pair": pair.upper(),
        "data": {
            "as_of": df["date"].iloc[-1],
            "level": float(df["rate"].iloc[-1]),
            "vol_30d": vol_30d,
            "trend": trend,
            "window_days": window_days,
        },
    }


def fx_summary(pair: str) -> dict:
    return fx_signals(pair=pair, window_days=90)


def latest_event_summary() -> dict:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT event_type, decision_date, value, delta, source_url
            FROM events
            ORDER BY decision_date DESC
            LIMIT 1
            """,
        ).fetchone()

    if not row:
        return {"latest": None}

    return {
        "latest": {
            "event_type": row["event_type"],
            "decision_date": row["decision_date"],
            "value": row["value"],
            "delta": row["delta"],
            "source_url": row["source_url"],
        }
    }


def latest_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()
