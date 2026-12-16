"""As-of event **persistence** features (Phase 5 step 3a).

Turns the curated catalysts (`reference/curated_events.py`) into features computed
**as of a snapshot date `d` in half T**, honoring the user's "decisions hold through a
period" point: a regime set in a *prior* half still rules this one until superseded.
Strict as-of discipline — only events dated ``≤ d`` are ever consulted, so a backtest
at `d` cannot see the future.

Two families (see `event_harvester.md` §Persistence):
- **Stock (prevailing state):** `regime_{name}_active` (1 if the interval covers `d`)
  and `regime_{name}_active_frac` (share of the elapsed half `[half_start … d]` spent
  in that state — carries forward from prior halves automatically).
- **Flow / proximity:** for point events, `evt_{name}_days_since` (days since the most
  recent occurrence ``≤ d``, capped) and `evt_{name}_year_flag` (1 if one falls in the
  half's calendar year on or before `d`).
"""

from __future__ import annotations

from datetime import date

from abojani_insight.reference.curated_events import CURATED, CuratedEvent

# Cap for "days since" so a long-ago election doesn't dominate the scale.
_DAYS_SINCE_CAP = 730.0


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _overlap_days(a0: date, a1: date, b0: date, b1: date) -> int:
    """Number of days in [a0,a1] that also lie in [b0,b1] (all inclusive-ish)."""
    lo = max(a0, b0)
    hi = min(a1, b1)
    return max((hi - lo).days, 0)


def _applies(e: CuratedEvent, ticker: str) -> bool:
    return e.scope == "macro" or e.scope.upper() == ticker.upper()


def persistence_features(
    ticker: str, half_start: str, as_of: str,
    events: list[CuratedEvent] | None = None,
) -> dict:
    """All persistence features for ``ticker`` as of ``as_of`` within half T.

    The schema is **ticker-invariant**: every curated event contributes its feature
    stems for every ticker, but a company-scoped event (e.g. Safaricom Ethiopia) reads
    as *inactive* (0 / capped) for tickers it doesn't apply to — so the pooled model
    sees one stable column set with correct semantics. ``half_start`` bounds the
    flow/active-fraction window; ``as_of`` is the snapshot date (nothing after it is
    ever consulted).
    """
    evs = events if events is not None else CURATED
    d = _d(as_of)
    hs = _d(half_start)
    out: dict[str, float] = {}

    for name in sorted({e.name for e in evs}):
        group = [e for e in evs if e.name == name]
        kind = group[0].kind
        applicable = [e for e in group if _applies(e, ticker)]
        if kind == "regime":
            active = 0.0
            frac_days = 0
            elapsed = max((d - hs).days, 1)
            for e in applicable:
                start = _d(e.start)
                if start > d:
                    continue  # future regime — as-of safety
                end = _d(e.end) if e.end else d  # open interval ⇒ ongoing through d
                if e.end is None or _d(e.end) > d:
                    active = 1.0
                frac_days += _overlap_days(hs, d, start, end)
            out[f"regime_{name}_active"] = active
            out[f"regime_{name}_active_frac"] = min(frac_days / elapsed, 1.0)
        else:  # point
            points = sorted(_d(e.start) for e in applicable if _d(e.start) <= d)
            if points:
                last = points[-1]
                out[f"evt_{name}_days_since"] = min(float((d - last).days), _DAYS_SINCE_CAP)
                out[f"evt_{name}_year_flag"] = 1.0 if any(p.year == d.year for p in points) else 0.0
            else:
                out[f"evt_{name}_days_since"] = _DAYS_SINCE_CAP
                out[f"evt_{name}_year_flag"] = 0.0
    return out


def persistence_feature_names() -> list[str]:
    """Stable list of persistence feature stems (ticker-invariant schema)."""
    return list(persistence_features("SCOM", "2000-01-01", "2100-01-01"))


__all__ = ["persistence_features", "persistence_feature_names"]


__all__ = ["persistence_features", "persistence_feature_names"]
