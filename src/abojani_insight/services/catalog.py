from __future__ import annotations

"""Catalog helpers for the dashboard: which tickers/targets/methods are available.

Thin read-only lookups the SPA needs to populate selectors and the overview grid.
No new tables — joins live financials data to the static entity registry.
"""

from abojani_insight.db import get_conn
from abojani_insight.reference.master_data import ENTITIES
from abojani_insight.services.models import SUPPORTED_TARGETS, available_models

# Forecasters that need no optional deps (pure pandas over the P&L history).
_ALWAYS_METHODS = ("drift", "repeat_last")
# VARX/SRMR need statsmodels — only offered when it's installed (see below).
_STATSMODELS_METHODS = ("srmr", "varx")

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
    """Forecast methods usable in this environment (filtered by installed deps).

    drift/repeat_last always work; VARX/SRMR need statsmodels; the registry
    models (ridge/ols/elasticnet/lightgbm/tabpfn) are probed by available_models.
    """
    methods = list(_ALWAYS_METHODS)
    try:
        import statsmodels  # noqa: F401

        methods += list(_STATSMODELS_METHODS)
    except Exception:
        pass
    return methods + available_models()
