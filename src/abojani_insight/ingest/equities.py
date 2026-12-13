from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

import pandas as pd

from abojani_insight.db import get_conn


@dataclass(frozen=True)
class EquityPrice:
    ticker: str
    date: str
    close: float
    volume: float | None
    source: str | None
    adj_vwap: float | None = None


def ingest_equities(prices: Iterable[EquityPrice]) -> int:
    inserted = 0
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        for price in prices:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO equities_prices_daily (
                    ticker,
                    date,
                    close,
                    adj_vwap,
                    volume,
                    source,
                    ingested_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    price.ticker,
                    price.date,
                    price.close,
                    price.adj_vwap,
                    price.volume,
                    price.source,
                    now,
                ),
            )
            inserted += cur.rowcount
        conn.commit()
    return inserted


def parse_equities_csv(df: pd.DataFrame, source: str | None) -> list[EquityPrice]:
    required = {"ticker", "date", "close"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")

    has_adj_vwap = "adj_vwap" in df.columns
    prices: list[EquityPrice] = []
    for _, row in df.iterrows():
        prices.append(
            EquityPrice(
                ticker=str(row["ticker"]).upper(),
                date=str(row["date"]),
                close=float(row["close"]),
                volume=_safe_float(row, "volume"),
                source=source,
                adj_vwap=_safe_float(row, "adj_vwap") if has_adj_vwap else None,
            )
        )
    return prices


def _safe_float(row: pd.Series, key: str) -> float | None:
    if key not in row:
        return None
    value = row[key]
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
