"""Run the event harvester for a date window (Phase 5 step 3b scaffold).

With no real search/LLM backend configured (defaults are null), this performs the full
control flow and harvests nothing — proving the wiring without any network call. To go
live: register a real search backend + Claude-API client, set ABOJANI_SEARCH_BACKEND /
ABOJANI_SEARCH_API_KEY / ABOJANI_LLM_BACKEND / ABOJANI_LLM_API_KEY, then schedule this
daily for the current in-progress half.

Usage: poetry run python scripts/harvest_events.py --start 2026-07-01 --end 2026-12-31
"""

from __future__ import annotations

import argparse
from datetime import date


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True, help="window start ISO date")
    ap.add_argument("--end", required=True, help="window end ISO date")
    args = ap.parse_args()

    from abojani_insight.db import get_conn, init_db
    from abojani_insight.ingest.web_events import harvest

    init_db()
    with get_conn() as conn:
        res = harvest(date.fromisoformat(args.start), date.fromisoformat(args.end), conn=conn)
    print(f"run={res.run_id}  in={res.rows_in}  loaded={res.rows_loaded}  "
          f"rejected={res.rows_rejected}  errors={len(res.errors)}")
    if res.rows_in == 0:
        print("No candidates — configure a real search+LLM backend to harvest live "
              "(see scripts/harvest_events.py docstring).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
