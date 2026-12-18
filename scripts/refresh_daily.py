"""Daily refresh of the live numeric series (Phase 5 step 3 — the daily loop).

Brings the markers the live nowcast reads up to date, then clears the feature cache
so the next nowcast reflects them. Each source is isolated (one failure never stops
the rest) and recorded in ``ingest_runs``. Run on a daily schedule (cron), then run
``scripts/live_nowcast.py`` (or hit the live endpoint).

Refreshable here:
  * FX           — precedence **CBK → Yahoo → Alpha Vantage** (INSERT OR IGNORE by order):
                     - CBK forex page (no key), authoritative.      `connectors/cbk_fx`
                     - Yahoo closes, calibrated, fill CBK's gaps.    `connectors/yahoo_fx`
                     - Alpha Vantage (key), live tertiary gap-fill.  `connectors/alpha_vantage_fx`
  * Global macro — FRED (needs ABOJANI_FRED_API_KEY).      `connectors/fred`
  * KE policy    — ECB/IMF SDMX (needs ABOJANI_*_SERIES_KEY). `connectors/policy_rates`

NOT refreshable (no live connector — loaded from historical xlsx): NSE **equities**
and **indices**. Their markers stay frozen at last load; the live nowcast flags them
as stale. Wiring an NSE price feed is the one piece that would make the equity/index
markers live too.

Usage:  ABOJANI_FRED_API_KEY=… poetry run python scripts/refresh_daily.py
"""

from __future__ import annotations

import os
from datetime import datetime, timezone


def _record_run(conn, source, status, loaded, error=""):
    conn.execute(
        "INSERT INTO ingest_runs (source, dataset, started_at, finished_at, status, "
        "rows_loaded, error) VALUES (?,?,?,?,?,?,?)",
        (source, "daily_refresh", _now(), _now(), status, loaded, error),
    )
    conn.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _refresh_fx() -> int:
    from abojani_insight.connectors.cbk_fx import fetch_cbk_fx_rates
    from abojani_insight.ingest.fx import FxRate, ingest_fx_rates
    return ingest_fx_rates([FxRate(**r) for r in fetch_cbk_fx_rates()])


def _refresh_fx_yahoo() -> int:
    # Fallback FX: CBK sits behind a Sucuri WAF that requests can't pass (worse from a
    # datacenter IP). Yahoo closes, calibrated to CBK-equivalent levels, fill any date
    # CBK didn't — fx_rates_daily is UNIQUE(pair,date) INSERT OR IGNORE, so a real CBK
    # value always wins. See connectors/yahoo_fx for the validation.
    from abojani_insight.connectors.yahoo_fx import fetch_yahoo_fx_rates
    from abojani_insight.ingest.fx import FxRate, ingest_fx_rates
    return ingest_fx_rates([FxRate(**r) for r in fetch_yahoo_fx_rates()])


def _refresh_fx_av() -> int:
    # Live tertiary FX: Alpha Vantage (key-based, datacenter-reliable). Short history, so
    # only fills recent dates CBK *and* Yahoo both missed. Needs ABOJANI_ALPHAVANTAGE_API_KEY.
    # Precedence CBK → Yahoo → AV is set by this function running last + INSERT OR IGNORE.
    from abojani_insight.connectors.alpha_vantage_fx import fetch_av_fx_rates
    from abojani_insight.ingest.fx import FxRate, ingest_fx_rates
    return ingest_fx_rates([FxRate(**r) for r in fetch_av_fx_rates()])


def _refresh_fred() -> int:
    key = os.getenv("ABOJANI_FRED_API_KEY")
    if not key:
        raise RuntimeError("ABOJANI_FRED_API_KEY not set — skipping FRED")
    from abojani_insight.connectors.fred import FRED_SERIES, fetch_fred_series
    from abojani_insight.ingest.policy_rates import PolicyRateRecord, ingest_policy_rates
    base = os.getenv("ABOJANI_FRED_BASE", "https://api.stlouisfed.org/fred")
    total = 0
    for fred_id in FRED_SERIES:
        s = fetch_fred_series(fred_id, key, base)
        total += ingest_policy_rates([
            PolicyRateRecord(source="fred", series=s.series, date=d, value=v, unit=s.unit)
            for d, v in s.data
        ])
    return total


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv()  # read .env locally (FX/FRED keys, DATABASE_URL); no-op on Render
    from abojani_insight.db import get_conn, init_db
    from abojani_insight.features.half_year import clear_feature_cache

    init_db()
    sources = [
        ("fx_cbk", _refresh_fx),
        ("fx_yahoo_fallback", _refresh_fx_yahoo),
        ("fx_alphavantage_live", _refresh_fx_av),
        ("global_macro_fred", _refresh_fred),
    ]
    print(f"{'source':20} {'status':8} {'loaded':>7}")
    print("-" * 40)
    with get_conn() as conn:
        for name, fn in sources:
            try:
                loaded = fn()
                _record_run(conn, name, "ok", loaded)
                print(f"{name:20} {'ok':8} {loaded:>7}")
            except Exception as exc:  # per-source isolation
                _record_run(conn, name, "error", 0, f"{type(exc).__name__}: {exc}")
                print(f"{name:20} {'skip':8} {'—':>7}  ({exc})")
    clear_feature_cache()
    print("\nNSE equities/indices: no live connector (stale until an NSE feed is wired).")
    print("Feature cache cleared. Run scripts/live_nowcast.py for the refreshed belief.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
