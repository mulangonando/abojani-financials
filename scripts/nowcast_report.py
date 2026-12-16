"""Phase 5 step-2 nowcast report.

Runs the same-half nowcast walk-forward for each method and prints:
  1. A **lead-time table** per method: pooled directional metrics at each snapshot
     (how early in the half the correct direction is called).
  2. A **near-close comparison** (final snapshot, f=1.0) against the Phase 5 step-1
     next-half forecast baseline, so the gain in reversal-recall / down-accuracy
     from nowcasting is explicit.

Usage:
  poetry run python scripts/nowcast_report.py [--target net_profit] [--tabpfn]
"""

from __future__ import annotations

import argparse
import sys


def _fmt(m: dict | None) -> str:
    if not m or not m.get("n_scored"):
        return f"{'—':>6}"
    def pct(x):
        return f"{100 * x:4.1f}" if x is not None else "  — "
    return (f"{m['n_scored']:>4}  {pct(m['directional_accuracy'])}  "
            f"{pct(m['up_accuracy'])}  {pct(m['down_accuracy'])}  "
            f"{pct(m['balanced_accuracy'])}  {pct(m['reversal_recall'])}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="net_profit")
    ap.add_argument("--tabpfn", action="store_true", help="include TabPFN (slow)")
    args = ap.parse_args()

    from abojani_insight.features.nowcast import load_nowcast_matrix, SNAPSHOTS
    from abojani_insight.services.nowcast import nowcast_backtest

    matrix = load_nowcast_matrix()
    methods = ["seasonal", "ridge", "lightgbm", "lightgbm_quantile"]
    if args.tabpfn:
        methods.append("tabpfn")

    print(f"\nSame-half NOWCAST — target={args.target}, "
          f"lead-time by elapsed fraction of the half\n")
    header = "method          f    n   dir%   up%  down%  bal%  rev%"
    for method in methods:
        res = nowcast_backtest(target=args.target, method=method, matrix=matrix)
        print(header if method == methods[0] else "")
        print("-" * len(header))
        for f in SNAPSHOTS:
            m = res["metrics_by_snapshot"].get(f)
            print(f"{method:<14} {f:4.2f}  {_fmt(m)}")
        sys.stdout.flush()

    # near-close (f=1.0) summary line per method for the comparison table
    print("\nNear-close (f=1.00) nowcast vs step-1 next-half baseline:\n")
    print("method                n   dir%   up%  down%  bal%  rev%")
    print("-" * 56)
    for method in methods:
        res = nowcast_backtest(target=args.target, method=method, matrix=matrix)
        m = res["metrics_by_snapshot"].get(1.0)
        print(f"nowcast:{method:<14} {_fmt(m)}")
    print("\n(step-1 baseline for net_profit — TabPFN next-half: "
          "dir 68.0 / down 55.1 / rev 86.2; drift: dir 53.1 / down 27.6 / rev 41.4)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
