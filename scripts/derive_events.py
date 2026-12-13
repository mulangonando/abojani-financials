"""Derive policy-rate decision events from loaded daily series.

Usage:
    poetry run python scripts/derive_events.py

Turns each change in the KE_CBR daily series into a policy_rate_cbr event.
Re-runnable (INSERT OR IGNORE on the events UNIQUE key).
"""

from __future__ import annotations

from abojani_insight.db import init_db
from abojani_insight.ingest.derived_events import derive_cbr_events


def main() -> None:
    init_db()
    inserted = derive_cbr_events()
    print(f"Derived and inserted {inserted} policy_rate_cbr event(s) from KE_CBR")


if __name__ == "__main__":
    main()
