from __future__ import annotations

"""Load half-year P&L statements into financials_half_year.

Mirrors scripts/load_historical.py: init + seed masters, iterate the statement
descriptors with per-file error isolation, print a summary. Re-runnable
(INSERT OR IGNORE).
"""

from abojani_insight.db import init_db
from abojani_insight.ingest.statements import STATEMENTS, load_all
from abojani_insight.ingest.full_year import load_all_full_year
from abojani_insight.reference.master_data import seed_reference_data


def main() -> None:
    init_db()
    seed_reference_data()

    results = load_all(STATEMENTS)

    name_w = max(len(r.path) for r in results)
    header = f"{'file'.ljust(name_w)}  {'ticker':6}  {'in':>5}  {'loaded':>6}  {'skip':>5}  errors"
    print(header)
    print("-" * len(header))

    totals = {"in": 0, "loaded": 0, "skipped": 0, "errors": 0}
    for r in results:
        err = r.errors[0] if r.errors else ""
        print(
            f"{r.path.ljust(name_w)}  {r.ticker:6}  {r.periods_in:>5}  "
            f"{r.loaded:>6}  {r.skipped:>5}  {err}"
        )
        totals["in"] += r.periods_in
        totals["loaded"] += r.loaded
        totals["skipped"] += r.skipped
        totals["errors"] += len(r.errors)

    print("-" * len(header))
    print(
        f"{'TOTAL'.ljust(name_w)}  {'':6}  {totals['in']:>5}  "
        f"{totals['loaded']:>6}  {totals['skipped']:>5}  {totals['errors']} file error(s)"
    )

    failed = [r for r in results if r.errors]
    if failed:
        print(f"\n{len(failed)} file(s) had errors:")
        for r in failed:
            for e in r.errors:
                print(f"  {r.path} [{r.ticker}]: {e}")

    # Derive true H2 halves from the Full-Year workbooks (H2 = Full-Year - H1).
    fy_results = load_all_full_year()
    print("\nFull-Year -> derived H2 (= Full-Year - H1):")
    fyw = max(len(r.ticker) for r in fy_results)
    for r in fy_results:
        err = f"  {r.errors[0]}" if r.errors else ""
        print(
            f"  {r.ticker.ljust(fyw)}  fy_years={r.fy_years:>2}  "
            f"h2_loaded={r.h2_loaded:>2}  neg_dropped={r.skipped_negative}{err}"
        )
    print(f"  TOTAL H2 rows loaded: {sum(r.h2_loaded for r in fy_results)}")

    # Refresh the prebuilt feature matrix so the shipped pickle matches the DB.
    from abojani_insight.features.half_year import save_feature_matrix

    dest = save_feature_matrix()
    print(f"\nPrebuilt feature matrix refreshed -> {dest}")

    # Refresh the serving cache (precomputed backtests/comparisons) in a fresh
    # process so it computes against the just-updated data, not a stale cache.
    import subprocess
    import sys

    print("Rebuilding serving cache (precomputed backtests/comparisons)...")
    subprocess.run([sys.executable, "scripts/build_serving_cache.py"], check=False)


if __name__ == "__main__":
    main()
