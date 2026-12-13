from __future__ import annotations

"""Load the full historical dataset into SQLite.

Mirrors scripts/load_samples.py but iterates the declarative descriptor
catalogue with per-file error isolation: one bad file is reported and skipped,
never aborting the run. Re-runnable — INSERT OR IGNORE makes a second run a
no-op (0 new rows).
"""

from abojani_insight.db import init_db
from abojani_insight.ingest.historical import DESCRIPTORS, load_all
from abojani_insight.reference.master_data import seed_reference_data


def main() -> None:
    init_db()
    seed_reference_data()

    results = load_all(DESCRIPTORS)

    name_w = max(len(r.path) for r in results)
    header = f"{'file'.ljust(name_w)}  {'domain':8}  {'in':>7}  {'loaded':>7}  {'skip':>6}  errors"
    print(header)
    print("-" * len(header))

    totals = {"in": 0, "loaded": 0, "skipped": 0, "errors": 0}
    for r in results:
        err = r.errors[0] if r.errors else ""
        print(
            f"{r.path.ljust(name_w)}  {r.domain:8}  {r.rows_in:>7}  "
            f"{r.loaded:>7}  {r.skipped:>6}  {err}"
        )
        totals["in"] += r.rows_in
        totals["loaded"] += r.loaded
        totals["skipped"] += r.skipped
        totals["errors"] += len(r.errors)

    print("-" * len(header))
    print(
        f"{'TOTAL'.ljust(name_w)}  {'':8}  {totals['in']:>7}  "
        f"{totals['loaded']:>7}  {totals['skipped']:>6}  {totals['errors']} file error(s)"
    )

    failed = [r for r in results if r.errors]
    if failed:
        print(f"\n{len(failed)} file(s) had errors:")
        for r in failed:
            for e in r.errors:
                print(f"  {r.path}: {e}")


if __name__ == "__main__":
    main()
