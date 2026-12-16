"""Harvest orchestrator (Phase 5 step 3b scaffold).

Wires watchlist → search → source-allowlist → LLM extract → confidence/as-of filter →
content-hash dedup → upsert into ``company_announcements`` / ``events`` with an
``ingest_runs`` lineage row. The search and extract steps are **injectable** (default
to the real module functions, which themselves default to inert null backends), so the
whole control flow is unit-tested with fakes and makes no network call until a backend
and keys are configured.

As-of / leakage discipline: an event is kept only if
``window_start <= event_date <= window_end`` — the real occurrence date, never the
fetch date. Idempotent: re-running the same window inserts nothing new (UNIQUE on
content hash). This is the LIVE, going-forward path; historic training uses the curated
seed (`reference/curated_events.py`), never a retroactive search (hindsight leak).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from abojani_insight.connectors.event_extractor import CandidateEvent, extract_events
from abojani_insight.connectors.web_search import domain_of, search
from abojani_insight.reference.watchlist import WATCHLIST, WatchItem, expand_queries


@dataclass
class HarvestResult:
    run_id: int | None
    rows_in: int = 0
    rows_loaded: int = 0
    rows_rejected: int = 0
    errors: list[str] = field(default_factory=list)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _content_hash(c: CandidateEvent) -> str:
    key = f"{c.scope}|{c.ticker}|{c.event_type}|{c.event_date}|{c.source_url}"
    return hashlib.sha256(key.encode()).hexdigest()


def _years(window_start: date, window_end: date) -> list[int]:
    return list(range(window_start.year, window_end.year + 1))


def _upsert(conn, c: CandidateEvent, run_id: int | None) -> bool:
    """Insert one candidate; return True if a new row landed (False if a dup)."""
    h = _content_hash(c)
    if c.scope == "company":
        cur = conn.execute(
            "INSERT OR IGNORE INTO company_announcements (ticker, announcement_type, "
            "event_date, effective_from, tone, magnitude, headline, source_url, "
            "source_name, confidence, raw_excerpt, content_hash, ingest_run_id, "
            "ingested_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (c.ticker, c.event_type, c.event_date, c.event_date, c.tone, c.magnitude,
             c.headline, c.source_url, c.source_name, c.confidence, c.raw_excerpt, h,
             run_id, _now()),
        )
    else:
        cur = conn.execute(
            "INSERT OR IGNORE INTO events (event_type, decision_date, effective_from, "
            "tone, magnitude, source_url, source_name, confidence, raw_text, "
            "ingested_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (c.event_type, c.event_date, c.event_date, c.tone, c.magnitude,
             c.source_url, c.source_name, c.confidence, c.raw_excerpt, _now()),
        )
    return cur.rowcount > 0


def _start_run(conn, window_start, window_end) -> int | None:
    cur = conn.execute(
        "INSERT INTO ingest_runs (source, dataset, query, started_at, status) "
        "VALUES (?,?,?,?,?)",
        ("web_harvester", "events", f"{window_start}..{window_end}", _now(), "running"),
    )
    return cur.lastrowid


def _finish_run(conn, run_id, res: HarvestResult) -> None:
    if run_id is None:
        return
    conn.execute(
        "UPDATE ingest_runs SET finished_at=?, status=?, rows_in=?, rows_loaded=?, "
        "rows_rejected=?, error=? WHERE id=?",
        (_now(), "ok" if not res.errors else "partial", res.rows_in, res.rows_loaded,
         res.rows_rejected, "; ".join(res.errors)[:2000], run_id),
    )


def harvest(window_start: date, window_end: date, *, conn,
            watchlist: list[WatchItem] = WATCHLIST,
            search_fn=search, extract_fn=extract_events,
            fetch_fn=None) -> HarvestResult:
    """Run the harvest for a date window against an open DB connection.

    ``search_fn`` / ``extract_fn`` / ``fetch_fn`` are injectable for tests and for
    swapping in real backends. With the defaults' null backends this performs the full
    control flow but finds nothing. ``fetch_fn(url) -> str | None`` optionally fetches
    page text; omitted ⇒ the extractor uses the result snippet.
    """
    res = HarvestResult(run_id=_start_run(conn, window_start, window_end))
    for item in watchlist:
        for year in _years(window_start, window_end):
            for query in expand_queries(item, year):
                try:
                    results = search_fn(query, window_start, window_end)
                except Exception as exc:  # per-query isolation
                    res.errors.append(f"search {query!r}: {type(exc).__name__}")
                    continue
                for r in results:
                    if domain_of(r.url) not in set(item.source_allowlist):
                        continue  # source allowlist
                    page_text = fetch_fn(r.url) if fetch_fn else None
                    for c in extract_fn(r, page_text, item):
                        res.rows_in += 1
                        if not (window_start <= date.fromisoformat(c.event_date) <= window_end):
                            res.rows_rejected += 1  # as-of discipline
                            continue
                        if _upsert(conn, c, res.run_id):
                            res.rows_loaded += 1
                        else:
                            res.rows_rejected += 1  # dedup
    _finish_run(conn, res.run_id, res)
    conn.commit()
    return res


__all__ = ["harvest", "HarvestResult"]
