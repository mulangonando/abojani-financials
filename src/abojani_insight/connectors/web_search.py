"""Pluggable web-search backend for the event harvester (Phase 5 step 3b scaffold).

One narrow interface — ``search(query, since, until, max_results)`` → a list of
``SearchResult`` — behind which a real backend (Tavily / Brave / Bing / SerpAPI)
plugs in, selected by ``ABOJANI_SEARCH_BACKEND`` with its key in
``ABOJANI_SEARCH_API_KEY``. The default backend is **null** (returns nothing, no
network), so importing and wiring the harvester never makes an external call until a
backend is explicitly configured. Results are date-bounded to the half window so
they're period-relevant, and each carries its source domain for the allowlist check.

SECURITY: a ``SearchResult`` is untrusted data from the open web. Nothing here
executes or trusts its content; the extractor treats it as data only (see
`event_extractor.py`).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from typing import Callable
from urllib.parse import urlparse


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str
    published_date: str | None  # ISO, from result metadata (may be None)
    source: str                 # registrable domain, lower-cased


def domain_of(url: str) -> str:
    net = urlparse(url).netloc.lower()
    return net[4:] if net.startswith("www.") else net


# A backend is any callable with this signature.
SearchFn = Callable[[str, "date | None", "date | None", int], list[SearchResult]]

_BACKENDS: dict[str, SearchFn] = {}


def register_backend(name: str, fn: SearchFn) -> None:
    _BACKENDS[name] = fn


def _null_backend(query: str, since: date | None, until: date | None,
                  max_results: int = 10) -> list[SearchResult]:
    """Default: no network, no results. Keeps the harvester inert until configured."""
    return []


register_backend("null", _null_backend)


def get_backend(name: str | None = None) -> SearchFn:
    """Resolve the configured backend. Defaults to ``ABOJANI_SEARCH_BACKEND`` or null.

    A real backend registers itself (``register_backend("tavily", fn)``) and reads its
    key from ``ABOJANI_SEARCH_API_KEY`` inside ``fn``; this scaffold ships only null.
    """
    name = name or os.getenv("ABOJANI_SEARCH_BACKEND", "null")
    if name not in _BACKENDS:
        raise ValueError(
            f"search backend {name!r} not registered; available={sorted(_BACKENDS)}. "
            "Register a real backend (Tavily/Brave/Bing) and set ABOJANI_SEARCH_API_KEY."
        )
    return _BACKENDS[name]


def search(query: str, since: date | None = None, until: date | None = None,
           max_results: int = 10, backend: str | None = None) -> list[SearchResult]:
    """Run one date-bounded query through the configured backend."""
    return get_backend(backend)(query, since, until, max_results)


__all__ = ["SearchResult", "SearchFn", "search", "register_backend", "get_backend",
           "domain_of"]
