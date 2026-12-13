"""Load US/global macro from FRED into policy_rates_daily (source='fred').

Usage:
    ABOJANI_FRED_API_KEY=<key> poetry run python scripts/fetch_fred.py

Fetches each series in the FRED catalogue (Fed funds, US 10Y, Brent, USD index)
and ingests via the existing ingest_policy_rates. Re-runnable (INSERT OR IGNORE).
The key is read from the environment and never written to disk.
"""

from __future__ import annotations

import os
import sys

from abojani_insight.connectors.fred import FRED_SERIES, fetch_fred_series
from abojani_insight.db import init_db
from abojani_insight.ingest.policy_rates import PolicyRateRecord, ingest_policy_rates


def main() -> None:
    api_key = os.getenv("ABOJANI_FRED_API_KEY")
    if not api_key:
        sys.exit("ABOJANI_FRED_API_KEY is not set; see scripts/fetch_fred.py docstring")
    base = os.getenv("ABOJANI_FRED_BASE", "https://api.stlouisfed.org/fred")

    init_db()
    total = 0
    print(f"{'fred_id':14}  {'series':14}  {'points':>7}  {'loaded':>6}")
    print("-" * 48)
    for fred_id in FRED_SERIES:
        try:
            series = fetch_fred_series(fred_id, api_key, base)
        except Exception as exc:  # per-series isolation
            print(f"{fred_id:14}  {'':14}  {'ERR':>7}  {type(exc).__name__}: {exc}")
            continue
        records = [
            PolicyRateRecord(source="fred", series=series.series, date=d, value=v,
                             unit=series.unit)
            for d, v in series.data
        ]
        loaded = ingest_policy_rates(records)
        total += loaded
        print(f"{fred_id:14}  {series.series:14}  {len(records):>7}  {loaded:>6}")

    print("-" * 48)
    print(f"TOTAL loaded: {total}")


if __name__ == "__main__":
    main()
