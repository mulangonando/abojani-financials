from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

import pandas as pd

from abojani_insight.db import get_conn


@dataclass(frozen=True)
class PolicyRateRecord:
    source: str
    series: str
    date: str
    value: float
    unit: str | None


def ingest_policy_rates(records: Iterable[PolicyRateRecord]) -> int:
    inserted = 0
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        for record in records:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO policy_rates_daily (
                    source,
                    series,
                    date,
                    value,
                    unit,
                    ingested_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    record.source,
                    record.series,
                    record.date,
                    record.value,
                    record.unit,
                    now,
                ),
            )
            inserted += cur.rowcount
        conn.commit()
    return inserted


def parse_policy_rates_df(
    df: pd.DataFrame, source: str, series: str, unit: str | None = None
) -> list[PolicyRateRecord]:
    """Build policy-rate records from a normalized two-column frame.

    Expects canonical columns ``date`` and ``value`` (already coerced to ISO
    date / float by the caller). ``source``/``series``/``unit`` are injected
    constants, following the ``parse_*`` contract used by the other domains.
    """
    required = {"date", "value"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")

    records: list[PolicyRateRecord] = []
    for _, row in df.iterrows():
        date_value = row["date"]
        value = row["value"]
        if date_value is None or value is None or (isinstance(value, float) and pd.isna(value)):
            continue
        records.append(
            PolicyRateRecord(
                source=source,
                series=series,
                date=str(date_value),
                value=float(value),
                unit=unit,
            )
        )
    return records
