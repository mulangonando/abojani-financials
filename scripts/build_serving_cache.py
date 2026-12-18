from __future__ import annotations

"""Precompute the compute-heavy endpoint responses to data/serving_cache.pkl.

The walk-forward backtest and model comparison fit models live, which a 0.1-CPU
free instance can't do under the deep-dive's burst of requests (they saturate
the CPU and other requests 502). Since the data is static, precompute those
responses here (by hitting the real endpoints) and ship the pickle; the routes
then serve them as static reads. Re-run after any data reload;
scripts/load_financials.py calls this automatically.
"""

import os

# Compute everything fresh (don't read a stale cache while rebuilding it).
os.environ["ABOJANI_DISABLE_SERVING_CACHE"] = "1"

from abojani_insight.app import create_app  # noqa: E402
from abojani_insight.config import load_settings  # noqa: E402
from abojani_insight.db import get_conn  # noqa: E402
from abojani_insight.features.half_year import _db_fingerprint  # noqa: E402
from abojani_insight.services import serving_cache  # noqa: E402
from abojani_insight.services.catalog import forecastable_tickers, supported_targets  # noqa: E402


def main() -> None:
    app = create_app()
    client = app.test_client()
    key = load_settings().api_key
    headers = {"X-API-Key": key} if key else {}

    data: dict = {}
    tickers = [t["ticker"] for t in forecastable_tickers()]
    for tk in tickers:
        for target in supported_targets():
            for method in serving_cache.DEPLOY_METHODS:
                r = client.get(
                    f"/backtest/series?ticker={tk}&target={target}&method={method}",
                    headers=headers,
                )
                if r.status_code == 200:
                    data[serving_cache.backtest_key(tk, target, method)] = r.get_json()
            r = client.get(f"/forecast/compare?ticker={tk}&target={target}", headers=headers)
            if r.status_code == 200:
                payload = r.get_json()
                # Keep exactly the methods we precompute backtests for above
                # (serving_cache.DEPLOY_METHODS), so every row the dashboard
                # shows is one it can also backtest from the cache. All models
                # are computed here locally (heavy libs + TabPFN weights present)
                # and served by the torch-free deploy as static reads.
                payload["methods"] = {
                    m: payload["methods"][m]
                    for m in serving_cache.DEPLOY_METHODS
                    if m in payload.get("methods", {})
                }
                data[serving_cache.compare_key(tk, target)] = payload

    with get_conn() as conn:
        fingerprint = _db_fingerprint(conn)
    dest = serving_cache.save(data, fingerprint)
    print(f"wrote {dest} ({len(data)} cached responses)")


if __name__ == "__main__":
    main()
