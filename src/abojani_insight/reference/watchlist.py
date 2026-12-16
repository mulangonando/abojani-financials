"""Watchlist — the query catalog for the event harvester (Phase 5 step 3b scaffold).

Config, not logic: what to search for, which event types are allowed, and which
source domains are trusted. The orchestrator (`ingest/web_events.py`) iterates this.
Aimed at the **fine, name-specific catalysts** the step-3a measurement showed are the
only class worth harvesting (broad regimes added no direction lift — see
`directional_results.md` §Step 3a): profit warnings, guidance/dividend changes, M&A,
market entry, results surprises — plus the macro policy items for completeness.
"""

from __future__ import annotations

from dataclasses import dataclass

# Controlled vocabulary (event_harvester.md). The extractor must map to one of these
# or drop the candidate — no free-text event types reach the DB.
MACRO_EVENT_TYPES = ("policy_rate_fed", "policy_rate_boe", "policy_rate_cbr",
                     "election", "rate_cap_regime")
COMPANY_EVENT_TYPES = ("corp_results", "corp_profit_warning", "corp_guidance",
                       "corp_mna", "corp_market_entry", "corp_dividend", "corp_regulatory")
EVENT_TYPES = MACRO_EVENT_TYPES + COMPANY_EVENT_TYPES

# Reputable domains only. The orchestrator drops any result whose source domain is
# not on an item's allowlist before it ever reaches the extractor.
_CB = ("centralbank.go.ke", "federalreserve.gov", "bankofengland.co.uk")
_NEWS = ("reuters.com", "businessdailyafrica.com", "theeastafrican.co.ke", "nation.africa")
_MARKET = ("nse.co.ke",)
DEFAULT_SOURCES = _CB + _NEWS + _MARKET


@dataclass(frozen=True)
class WatchItem:
    scope: str                          # "macro" | "company"
    queries: tuple[str, ...]
    event_types: tuple[str, ...]
    source_allowlist: tuple[str, ...]
    ticker: str | None = None           # set for company scope


# The 12 modelled tickers (matches financials_half_year / STATEMENTS).
TICKERS = ("ABSA", "BAT", "COOP", "DTK", "EABL", "EQTY", "IMH", "KCB",
           "NCBA", "SBIC", "SCBK", "SCOM")

# Human names help the search queries; kept minimal (public names only).
_NAMES = {
    "ABSA": "Absa Bank Kenya", "BAT": "BAT Kenya", "COOP": "Co-operative Bank Kenya",
    "DTK": "Diamond Trust Bank", "EABL": "East African Breweries", "EQTY": "Equity Group",
    "IMH": "I&M Group", "KCB": "KCB Group", "NCBA": "NCBA Group",
    "SBIC": "Stanbic Holdings", "SCBK": "Standard Chartered Kenya", "SCOM": "Safaricom",
}


def _macro_items() -> list[WatchItem]:
    return [
        WatchItem("macro", ("Central Bank of Kenya MPC rate decision {year}",),
                  ("policy_rate_cbr",), _CB + _NEWS),
        WatchItem("macro", ("Federal Reserve interest rate decision {year}",),
                  ("policy_rate_fed",), _CB + _NEWS),
        WatchItem("macro", ("Bank of England base rate decision {year}",),
                  ("policy_rate_boe",), _CB + _NEWS),
        WatchItem("macro", ("Kenya general election {year}",),
                  ("election",), _NEWS),
    ]


def _company_items() -> list[WatchItem]:
    items = []
    for t in TICKERS:
        name = _NAMES[t]
        items.append(WatchItem(
            "company",
            (f"{name} profit warning {{year}}", f"{name} half year results {{year}}",
             f"{name} acquisition OR dividend OR guidance {{year}}"),
            COMPANY_EVENT_TYPES, DEFAULT_SOURCES, ticker=t,
        ))
    return items


WATCHLIST: list[WatchItem] = _macro_items() + _company_items()


def expand_queries(item: WatchItem, year: int) -> list[str]:
    """Fill the ``{year}`` placeholder for a given harvest year."""
    return [q.format(year=year) for q in item.queries]


__all__ = ["WatchItem", "WATCHLIST", "EVENT_TYPES", "MACRO_EVENT_TYPES",
           "COMPANY_EVENT_TYPES", "DEFAULT_SOURCES", "TICKERS", "expand_queries"]
