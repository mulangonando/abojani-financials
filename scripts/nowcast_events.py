"""Phase 5 step 3a — does adding curated event/persistence features help direction?

Builds the nowcast matrix WITH and WITHOUT the event persistence features and re-scores
the quantile models, so the lift (if any) from the curated catalysts is explicit. Prints
f=0.50 metrics at the default threshold and at the model's tuned threshold.

Usage: poetry run python scripts/nowcast_events.py [--tabpfn]
"""

from __future__ import annotations

import argparse
import sys


def _fmt(m):
    if not m or not m.get("n_scored"):
        return "   —"
    p = lambda x: f"{100 * x:4.1f}" if x is not None else "  — "
    return (f"{m['n_scored']:>4}  {p(m['directional_accuracy'])}  {p(m['up_accuracy'])}  "
            f"{p(m['down_accuracy'])}  {p(m['balanced_accuracy'])}  {p(m['reversal_recall'])}")


def _row(label, res, thr):
    from abojani_insight.services.nowcast import rescore_quantile
    m = rescore_quantile(res, 0.5, thr)
    print(f"{label:<34} {_fmt(m)}")
    sys.stdout.flush()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tabpfn", action="store_true")
    args = ap.parse_args()

    from abojani_insight.features.nowcast import load_nowcast_matrix
    from abojani_insight.services.nowcast import nowcast_backtest

    m_with = load_nowcast_matrix(include_events=True)
    m_without = load_nowcast_matrix(include_events=False)

    methods = [("lightgbm_quantile", (0.30, 0.35))]
    if args.tabpfn:
        methods.append(("tabpfn_quantile", (0.40, 0.50)))

    print("\nEvent persistence features — WITH vs WITHOUT (net_profit, f=0.50)\n")
    print(f"{'config':<34}    n   dir%   up%  down%  bal%  rev%")
    print("-" * 70)
    for method, thrs in methods:
        res_w = nowcast_backtest(target="net_profit", method=method, matrix=m_with)
        res_n = nowcast_backtest(target="net_profit", method=method, matrix=m_without)
        for thr in thrs:
            _row(f"{method}@{thr:.2f}  WITH events", res_w, thr)
            _row(f"{method}@{thr:.2f}  without", res_n, thr)
        print("-" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
