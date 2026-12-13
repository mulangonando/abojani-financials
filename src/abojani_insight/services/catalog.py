from __future__ import annotations

"""Catalog helpers for the dashboard: which tickers/targets/methods are available.

Thin read-only lookups the SPA needs to populate selectors and the overview grid.
No new tables — joins live financials data to the static entity registry.
"""

from abojani_insight.db import get_conn
from abojani_insight.reference.master_data import ENTITIES
from abojani_insight.services.models import SUPPORTED_TARGETS, available_models

# Non-registry forecasters that always exist (no optional deps).
_STRUCTURAL_METHODS = ("drift", "repeat_last", "srmr", "varx")

_ENTITY_BY_TICKER = {e.ticker: e for e in ENTITIES}


def forecastable_tickers() -> list[dict]:
    """Tickers that have half-year financials, with name/sector from the registry."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT ticker FROM financials_half_year ORDER BY ticker"
        ).fetchall()
    out: list[dict] = []
    for row in rows:
        tkr = row["ticker"]
        ent = _ENTITY_BY_TICKER.get(tkr)
        out.append(
            {
                "ticker": tkr,
                "name": ent.legal_name if ent else tkr,
                "sector": ent.sector if ent else None,
            }
        )
    return out


def supported_targets() -> list[str]:
    """P&L targets with a model path (revenue is a DB column but has no model)."""
    return list(SUPPORTED_TARGETS)


def available_methods() -> list[str]:
    """Forecast methods usable in this environment (registry filtered by deps)."""
    return list(_STRUCTURAL_METHODS) + available_models()
