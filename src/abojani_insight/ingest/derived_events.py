"""Derive discrete policy-rate decision events from a daily rate series.

The CBK publishes the Central Bank Rate (CBR) as a daily level that only moves
on an MPC decision, so each change in ``KE_CBR`` is one monetary-policy event.
We turn those changes into :class:`EventRecord` rows (``policy_rate_cbr``) with
the decision delta and tone, lighting up the ``evt_*`` features.

Continuous market series (T-bills, discount window) change almost every
observation and are NOT eventized here — they stay as numeric level features.
"""

from __future__ import annotations

from abojani_insight.ingest.events import EventRecord, ingest_events

CBR_SERIES = "KE_CBR"
CBR_EVENT_TYPE = "policy_rate_cbr"


def events_from_rate_series(
    points: list[tuple[str, float]],
    event_type: str,
    source_tag: str,
) -> list[EventRecord]:
    """One event per change in the (date, value) series, oldest first.

    The first observation sets the baseline (no event). Each later value that
    differs from the previous one emits an event with ``delta = new - old`` and
    a hawkish/dovish tone. ``source_url``/``raw_text`` are set so the events
    ``UNIQUE(event_type, decision_date, source_url, raw_text)`` key stays
    distinct across same-day decisions in different series.
    """
    events: list[EventRecord] = []
    prev: float | None = None
    for date, value in points:
        if prev is None:
            prev = value
            continue
        if value != prev:
            delta = value - prev
            events.append(
                EventRecord(
                    event_type=event_type,
                    decision_date=date,
                    effective_date=date,
                    value=value,
                    delta=delta,
                    tone="hawkish" if delta > 0 else "dovish",
                    source_url=f"derived:{source_tag}",
                    raw_text=f"{source_tag} {prev}->{value}",
                )
            )
            prev = value
    return events


def derive_cbr_events(conn=None) -> int:
    """Read KE_CBR from policy_rates_daily, derive events, ingest (idempotent)."""
    if conn is None:
        from abojani_insight.db import get_conn

        with get_conn() as c:
            return _derive_with_conn(c)
    return _derive_with_conn(conn)


def _derive_with_conn(conn) -> int:
    rows = conn.execute(
        "SELECT date, value FROM policy_rates_daily WHERE series = ? ORDER BY date ASC",
        (CBR_SERIES,),
    ).fetchall()
    points = [(str(d), float(v)) for d, v in rows if v is not None]
    events = events_from_rate_series(points, CBR_EVENT_TYPE, CBR_SERIES)
    return ingest_events(events)
