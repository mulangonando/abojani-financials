from __future__ import annotations

"""Baseline direction/turn-skill report across methods (Phase 5 step 1).

Quantifies how well each method calls the *direction* of the next half's move —
overall, on up- vs down-moves, and the key reversal-recall — pooled across the
panel. This is the ship-gate metric the nowcast work (same-half re-target, quantile
objective, events) must then improve. Measurement only; no modeling changes.

Usage: poetry run python scripts/direction_report.py [target] [method,method,...]
"""

import sys

from abojani_insight.services.backtest import backtest_series  # noqa: E402
from abojani_insight.services.catalog import forecastable_tickers  # noqa: E402
from abojani_insight.services.direction import directional_metrics, pool_counts  # noqa: E402


def main() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else "net_profit"
    methods = (
        sys.argv[2].split(",")
        if len(sys.argv) > 2
        else ["drift", "ridge", "ols", "elasticnet", "lightgbm", "varx", "srmr", "tabpfn"]
    )
    tickers = [t["ticker"] for t in forecastable_tickers()]

    print(f"Direction / turn-skill — target={target}, {len(tickers)} tickers, pooled\n")
    hdr = f"{'method':11} {'n':>4} {'dir%':>6} {'up%':>6} {'down%':>6} {'bal%':>6} {'rev-recall':>11} {'rev_n':>6}"
    print(hdr)
    print("-" * len(hdr))

    def pct(x: float | None) -> str:
        return f"{x*100:5.1f}" if x is not None else "   — "

    for method in methods:
        per_ticker = []
        for tk in tickers:
            try:
                bt = backtest_series(tk, target, method=method)
            except Exception:
                continue
            per_ticker.append(directional_metrics(bt["series"]))
        if not per_ticker:
            print(f"{method:11}  (no results)")
            continue
        p = pool_counts(per_ticker)
        print(
            f"{method:11} {p['n_scored']:>4} {pct(p['directional_accuracy'])} "
            f"{pct(p['up_accuracy'])} {pct(p['down_accuracy'])} {pct(p['balanced_accuracy'])} "
            f"{pct(p['reversal_recall']):>11} {p['reversal_n']:>6}"
        )

    print("\nRead: dir% = overall direction hit-rate; down% and rev-recall are the")
    print("hard, valuable cases (calling drops / calling reversals). Base rate of 'up'")
    print("in the panel is ~58%, so up% near that with low down%/rev-recall = momentum.")


if __name__ == "__main__":
    main()
