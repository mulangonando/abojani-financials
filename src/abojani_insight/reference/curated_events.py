"""Curated historic catalyst events (Phase 5 step 3a).

These are the turning-point catalysts that have **no daily numeric series** to carry
their persistence (unlike CBR / Fed / FX, where the windowed level already encodes
"holds through" — see `event_harvester.md` §Persistence). They are seeded from
**curated, high-confidence public dates** — NOT web search — so historic training
carries no hindsight leak (the live web harvester, step 3b, only runs going forward).

Each entry is either a **regime** (an interval state that persists until superseded —
`start`..`end`, `end=None` ⇒ still in effect) or a **point** event (an instant whose
effect is proximity/recency, e.g. an election). `scope="macro"` applies to every
ticker; otherwise `scope` is the specific ticker it affects.

Dates are deliberately conservative and verifiable:
- Kenya general elections: 2013-03-04, 2017-08-08 (+ 2017-10-26 court-ordered repeat),
  2022-08-09.
- 2016 bank interest-rate cap regime: effective 2016-09-14 (Banking (Amendment) Act
  2016), repealed by the Finance Act 2019, effective 2019-11-07.
- Safaricom Ethiopia operations (start-up losses dragging group profit): commercial
  launch 2022-10-06, ongoing.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CuratedEvent:
    name: str          # feature stem, e.g. "rate_cap", "election", "scom_ethiopia"
    scope: str         # "macro" | a ticker (e.g. "SCOM")
    kind: str          # "regime" (interval) | "point"
    event_type: str    # controlled vocab (event_harvester.md)
    start: str         # ISO — effective_from / the real occurrence date
    end: str | None = None   # ISO — effective_until (None = still in effect)
    tone: str = "neutral"
    source_name: str = "curated"


CURATED: list[CuratedEvent] = [
    # --- Kenya general elections (national uncertainty; affect all names) ------
    CuratedEvent("election", "macro", "point", "election", "2013-03-04", tone="neutral"),
    CuratedEvent("election", "macro", "point", "election", "2017-08-08", tone="neutral"),
    CuratedEvent("election", "macro", "point", "election", "2017-10-26", tone="neutral"),
    CuratedEvent("election", "macro", "point", "election", "2022-08-09", tone="neutral"),
    # --- 2016 bank interest-rate cap regime (structural; bank-heavy panel) -----
    CuratedEvent("rate_cap", "macro", "regime", "rate_cap_regime",
                 "2016-09-14", "2019-11-07", tone="negative"),
    # --- Safaricom Ethiopia entry (start-up losses drag group profit) ---------
    CuratedEvent("scom_ethiopia", "SCOM", "regime", "corp_market_entry",
                 "2022-10-06", None, tone="negative"),
]


def events_for(ticker: str) -> list[CuratedEvent]:
    """Curated events applicable to a ticker: macro ones + its own."""
    t = ticker.upper()
    return [e for e in CURATED if e.scope == "macro" or e.scope.upper() == t]


__all__ = ["CuratedEvent", "CURATED", "events_for"]
