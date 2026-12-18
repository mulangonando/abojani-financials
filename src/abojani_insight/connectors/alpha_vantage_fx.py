"""Alpha Vantage FX fallback (Phase 5 — key-based, datacenter-reliable FX).

The Yahoo fallback (`connectors/yahoo_fx`) has validated *data* but its public endpoint
throttles automated IPs (429), which is a real risk on Render's datacenter IP. Alpha
Vantage's ``FX_DAILY`` is a server-oriented, key-authenticated API that doesn't play the
rate-limit/WAF games the scraping sources do, so it's the reliable fallback.

Like Yahoo, it reports a market/interbank rate, so it was validated against our CBK
*indicative* history (``scripts/validate_fx_source.py``): AV's **level** matches CBK to
~0.16% (std ~0.1%). That validation is **level-only** — AV's free history is ~1.5 yr and
range-bound, too short/flat to test daily dynamics — so AV is the **live tertiary** source
only. The source precedence is **CBK → Yahoo → AV**, enforced by ``fx_rates_daily``'s
``UNIQUE(pair,date)`` + ``INSERT OR IGNORE`` and the insertion order in ``refresh_daily``:
CBK (authoritative history) is never overwritten, Yahoo fills any missing dates
(full-regime-validated), and AV only fills what's still missing (recent/live). The deep
history always stays CBK.

Key: ``ABOJANI_ALPHAVANTAGE_API_KEY`` (free at alphavantage.co/support/#api-key). Never
inlined or logged — read from the environment only. Rows are written ``source="alphavantage"``.
"""

from __future__ import annotations

import os
import time

import requests

_URL = "https://www.alphavantage.co/query"
# (from_symbol, to_symbol) for each stored KES pair.
_PAIR_SYMBOLS = {
    "USDKES": ("USD", "KES"),
    "EURKES": ("EUR", "KES"),
    "GBPKES": ("GBP", "KES"),
}
# CBK ≈ AV × factor. Measured by scripts/validate_fx_source.py (2025-06→2026-07 overlap):
# AV's level sits ~0.16% below CBK with a very tight std (~0.1%). Validation is level-only
# — AV's free history (~1.5 yr, range-bound) is too short/flat to test daily dynamics — so
# AV is used ONLY as the live tertiary fallback (CBK → Yahoo → AV); the deep history stays
# CBK. The level is what the half-aggregate FX features need, and AV nails it.
AV_CALIBRATION: dict[str, float] = {
    "USDKES": 1.00156,
    "EURKES": 1.00174,
    "GBPKES": 1.00173,
}


def fetch_av_fx_rates(
    pairs: list[str] | None = None,
    *,
    api_key: str | None = None,
    outputsize: str = "compact",
    apply_calibration: bool = True,
    session: requests.Session | None = None,
) -> list[dict]:
    """Daily FX for the given KES pairs from Alpha Vantage FX_DAILY.

    ``outputsize``: ``compact`` (last 100 days, for the daily refresh) or ``full`` (20+ yr,
    for one-off validation/backfill). Returns dicts shaped for
    :class:`abojani_insight.ingest.fx.FxRate`.
    """
    key = api_key or os.getenv("ABOJANI_ALPHAVANTAGE_API_KEY")
    if not key:
        raise RuntimeError("ABOJANI_ALPHAVANTAGE_API_KEY not set")
    pairs = pairs or list(_PAIR_SYMBOLS)
    sess = session or requests.Session()

    out: list[dict] = []
    for i, pair in enumerate(pairs):
        frm, to = _PAIR_SYMBOLS[pair]
        factor = AV_CALIBRATION.get(pair, 1.0) if apply_calibration else 1.0
        if i:
            time.sleep(1.0)  # free tier ~5 req/min
        resp = sess.get(_URL, params={
            "function": "FX_DAILY", "from_symbol": frm, "to_symbol": to,
            "outputsize": outputsize, "apikey": key,
        }, timeout=60)
        resp.raise_for_status()
        out.extend(_parse_fx_daily(resp.json(), pair, factor))
    return out


def _parse_fx_daily(payload: dict, pair: str, factor: float) -> list[dict]:
    """Pull (date, close) from an FX_DAILY response. Treated as untrusted data."""
    payload = payload or {}
    series = payload.get("Time Series FX (Daily)")
    if not series:
        # AV signals rate-limit/errors in these keys rather than HTTP status.
        msg = (payload.get("Note") or payload.get("Information")
               or payload.get("Error Message") or "no FX series returned")
        raise RuntimeError(f"Alpha Vantage {pair}: {str(msg)[:160]}")
    rows: list[dict] = []
    for date, fields in series.items():
        close = (fields or {}).get("4. close")
        if close is None:
            continue
        try:
            rate = float(close) * factor
        except (TypeError, ValueError):
            continue
        rows.append({"pair": pair, "date": date, "rate": round(rate, 4),
                     "source": "alphavantage"})
    return rows
