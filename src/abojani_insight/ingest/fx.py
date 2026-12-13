from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

import pandas as pd

from abojani_insight.db import get_conn


@dataclass(frozen=True)
class FxRate:
    pair: str
    date: str
    rate: float
    source: str | None


def ingest_fx_rates(rates: Iterable[FxRate]) -> int:
    inserted = 0
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        for rate in rates:
            try:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO fx_rates_daily (pair, date, rate, source, ingested_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (rate.pair, rate.date, rate.rate, rate.source, now),
                )
                inserted += cur.rowcount
            except Exception:
                conn.rollback()
                raise
        conn.commit()
    return inserted


def parse_fx_csv(df: pd.DataFrame, source: str | None) -> list[FxRate]:
    required = {"pair", "date", "rate"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")

    rates: list[FxRate] = []
    for _, row in df.iterrows():
        rates.append(
            FxRate(
                pair=str(row["pair"]).upper(),
                date=str(row["date"]),
                rate=float(row["rate"]),
                source=source,
            )
        )
    return rates
