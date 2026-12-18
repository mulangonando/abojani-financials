"""Yahoo Finance FX fallback (Phase 5 — live FX when CBK is unreachable).

The primary FX source (`connectors/cbk_fx`) scrapes the CBK forex page, but CBK now
sits behind a **Sucuri WAF JS challenge** that `requests` cannot pass — and that is worse
from a datacenter IP (i.e. the Render cron), so CBK scraping is unreliable for the
automated pipeline. This module is the measured, validated fallback.

**Why Yahoo is safe to splice onto the CBK history.** We compared Yahoo's `*=X` daily
closes against our entire CBK *indicative* history (2016-2026, ~2,100 overlapping days):

    pair     level corr   2022+ gap (Yahoo vs CBK)   CBK ≈ Yahoo ×
    USDKES   0.9992       -0.66%  (std 0.52)          1.00668
    EURKES   0.9986       -1.22%  (std 0.71)          1.01240
    GBPKES   0.9986       -1.23%  (std 0.74)          1.01254

The gap is a **stable, same-sign, tight-scatter** bias (Yahoo's market/interbank rate
sits just below CBK's indicative rate), and day-to-day *moves* are near-identical (the
near-1.0 correlation). So multiplying Yahoo by the per-pair factor below yields a
**CBK-equivalent level**, continuous with the historical series; returns/vol are
bias-free regardless. Factors are the 2022+ regime mean (the period relevant to live
nowcasting). JPY/KES is intentionally omitted — Yahoo has no `JPYKES=X`; it stays stale
when CBK is down (minor: the nowcast centers on USD/KES).

Rows are written with ``source="yahoo"`` and, because ``fx_rates_daily`` is
``UNIQUE(pair, date)`` with ``INSERT OR IGNORE``, they only ever **fill dates CBK has
not covered** — a real CBK value always wins. Revisit the factors if CBK becomes
reachable again and a fresh overlap can be measured.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import requests

# CBK ≈ Yahoo × factor (2022+ overlap mean). See module docstring for the measurement.
YAHOO_CALIBRATION: dict[str, float] = {
    "USDKES": 1.00668,
    "EURKES": 1.01240,
    "GBPKES": 1.01254,
}

_CHART_HOSTS = (
    "https://query1.finance.yahoo.com/v8/finance/chart/{sym}=X",
    "https://query2.finance.yahoo.com/v8/finance/chart/{sym}=X",
)
_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36")


def fetch_yahoo_fx_rates(
    pairs: list[str] | None = None,
    *,
    start: str | None = None,
    end: str | None = None,
    apply_calibration: bool = True,
    session: requests.Session | None = None,
) -> list[dict]:
    """Daily FX for the given KES pairs from Yahoo, calibrated to CBK-equivalent levels.

    ``start``/``end`` are ``YYYY-MM-DD`` (default: the trailing 30 days — enough to fill
    a refresh gap; pass an earlier ``start`` for a one-off backfill). Returns dicts shaped
    for :class:`abojani_insight.ingest.fx.FxRate`.
    """
    pairs = pairs or list(YAHOO_CALIBRATION)
    p1 = _epoch(start) if start else int(time.time()) - 30 * 86400
    p2 = _epoch(end) if end else int(time.time()) + 86400
    own_session = session is None
    sess = session or requests.Session()
    if own_session:
        _prime_session(sess)  # best-effort Yahoo cookies → fewer 429s
    params = {"period1": p1, "period2": p2, "interval": "1d"}

    out: list[dict] = []
    for i, pair in enumerate(pairs):
        factor = YAHOO_CALIBRATION.get(pair, 1.0) if apply_calibration else 1.0
        if i:
            time.sleep(0.5)  # be gentle — Yahoo throttles bursts
        payload = _get_chart(sess, pair, params)
        out.extend(_parse_chart(payload, pair, factor))
    return out


def _prime_session(sess: requests.Session) -> None:
    """Best-effort: fetch Yahoo's consent cookies so the data endpoints throttle less.

    Yahoo rate-limits the public ``query*`` endpoints hard for cookieless clients. A
    single hit to the consent host populates the A1/A3 cookies ``yfinance`` relies on.
    Never fatal — if it fails, the chart call still runs (and may 429, handled upstream).
    """
    try:
        sess.get("https://fc.yahoo.com", headers={"User-Agent": _UA}, timeout=15)
    except requests.RequestException:
        pass


def _get_chart(sess: requests.Session, pair: str, params: dict) -> dict:
    """GET the chart JSON, retrying on 429/5xx with backoff and the alternate host."""
    last_exc: Exception | None = None
    for attempt in range(3):
        for host in _CHART_HOSTS:
            try:
                resp = sess.get(host.format(sym=pair), params=params,
                                headers={"User-Agent": _UA}, timeout=60)
                if resp.status_code in (429, 500, 502, 503, 504):
                    last_exc = requests.HTTPError(f"{resp.status_code} for {pair}")
                    continue
                resp.raise_for_status()
                return resp.json()
            except requests.RequestException as exc:  # network error → try next host
                last_exc = exc
        time.sleep(1.5 * (attempt + 1))  # backoff before the next round
    raise last_exc or RuntimeError(f"Yahoo fetch failed for {pair}")


def _parse_chart(payload: dict, pair: str, factor: float) -> list[dict]:
    """Pull (date, close) pairs from a Yahoo v8 chart response. Treated as untrusted data."""
    chart = (payload or {}).get("chart") or {}
    if chart.get("error"):
        raise RuntimeError(f"Yahoo chart error for {pair}: {chart['error']}")
    results = chart.get("result") or []
    if not results:
        return []
    res = results[0]
    stamps = res.get("timestamp") or []
    quote = ((res.get("indicators") or {}).get("quote") or [{}])[0]
    closes = quote.get("close") or []

    rows: list[dict] = []
    for ts, close in zip(stamps, closes):
        if close is None:
            continue
        try:
            rate = float(close) * factor
            date = datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d")
        except (TypeError, ValueError):
            continue
        rows.append({"pair": pair, "date": date, "rate": round(rate, 4), "source": "yahoo"})
    return rows


def _epoch(day: str) -> int:
    return int(datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
