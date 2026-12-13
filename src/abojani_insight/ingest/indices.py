from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

import pandas as pd

from abojani_insight.db import get_conn


@dataclass(frozen=True)
class IndexPrice:
    index_code: str
    date: str
    value: float
    source: str | None


def ingest_indices(prices: Iterable[IndexPrice]) -> int:
    inserted = 0
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        for price in prices:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO index_prices_daily (
                    index_code,
                    date,
                    value,
                    source,
                    ingested_at
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (price.index_code, price.date, price.value, price.source, now),
            )
            inserted += cur.rowcount
        conn.commit()
    return inserted


def parse_indices_df(df: pd.DataFrame, source: str | None) -> list[IndexPrice]:
    required = {"index_code", "date", "value"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")

    prices: list[IndexPrice] = []
    for _, row in df.iterrows():
        prices.append(
            IndexPrice(
                index_code=str(row["index_code"]).upper(),
                date=str(row["date"]),
                value=float(row["value"]),
                source=source,
            )
        )
    return prices
