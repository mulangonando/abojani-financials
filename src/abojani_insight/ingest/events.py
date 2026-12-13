from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

from abojani_insight.db import get_conn


@dataclass(frozen=True)
class EventRecord:
    event_type: str
    decision_date: str
    effective_date: str | None
    value: float | None
    delta: float | None
    tone: str | None
    source_url: str | None
    raw_text: str | None


def ingest_events(events: Iterable[EventRecord]) -> int:
    inserted = 0
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        for event in events:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO events (
                    event_type,
                    decision_date,
                    effective_date,
                    value,
                    delta,
                    tone,
                    source_url,
                    raw_text,
                    ingested_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_type,
                    event.decision_date,
                    event.effective_date,
                    event.value,
                    event.delta,
                    event.tone,
                    event.source_url,
                    event.raw_text,
                    now,
                ),
            )
            inserted += cur.rowcount
        conn.commit()
    return inserted
