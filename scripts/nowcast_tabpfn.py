"""TabPFN nowcast run (Phase 5 step 2b).

Does TabPFN's native calibrated distribution top the tuned LightGBM-quantile?
Prints: point-TabPFN lead-time, tabpfn_quantile lead-time (default threshold), and a
P(down) threshold sweep at mid-half — mirroring the LightGBM-quantile analysis in
`directional_results.md` so the two are directly comparable.
"""

from __future__ import annotations

import sys


def _fmt(m):
    if not m or not m.get("n_scored"):
        return "   —"
    p = lambda x: f"{100 * x:4.1f}" if x is not None else "  — "
    return (f"{m['n_scored']:>4}  {p(m['directional_accuracy'])}  {p(m['up_accuracy'])}  "
            f"{p(m['down_accuracy'])}  {p(m['balanced_accuracy'])}  {p(m['reversal_recall'])}")


def main() -> int:
    from abojani_insight.features.nowcast import load_nowcast_matrix, SNAPSHOTS
    from abojani_insight.services.nowcast import nowcast_backtest, rescore_quantile

    matrix = load_nowcast_matrix()
    hdr = "         f    n   dir%   up%  down%  bal%  rev%"

    # point TabPFN
    print("\n== tabpfn (lead-time) ==")
    print(hdr)
    res = nowcast_backtest(target="net_profit", method="tabpfn", matrix=matrix)
    for f in SNAPSHOTS:
        print(f"      {f:4.2f}  {_fmt(res['metrics_by_snapshot'].get(f))}")
    sys.stdout.flush()

    # tabpfn_quantile — fit ONCE, then sweep thresholds in-memory (no refit)
    print("\n== tabpfn_quantile (lead-time, default thr=0.35) ==")
    print(hdr)
    resq = nowcast_backtest(target="net_profit", method="tabpfn_quantile", matrix=matrix)
    for f in SNAPSHOTS:
        print(f"      {f:4.2f}  {_fmt(resq['metrics_by_snapshot'].get(f))}")
    sys.stdout.flush()

    print("\n== tabpfn_quantile — P(down) threshold sweep @ f=0.50 (no refit) ==")
    print("thr     n   dir%   up%  down%  bal%  rev%")
    for thr in (0.25, 0.30, 0.35, 0.40, 0.50):
        print(f"{thr:.2f}  {_fmt(rescore_quantile(resq, 0.5, thr))}")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
