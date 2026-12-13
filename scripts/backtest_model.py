"""Compare every forecaster against the drift benchmark, per ticker.

Usage:
    poetry run python scripts/backtest_model.py [--target net_profit]

Runs each model's walk-forward backtest independently and prints a MAE table
(one row per ticker, one column per method) plus a per-method win count vs the
drift benchmark. Models that can't run in this environment (e.g. TabPFN without
a TABPFN_TOKEN) show as n/a. "Produce results separately" = each cell is an
independent backtest.
"""

from __future__ import annotations

import argparse
import warnings

warnings.filterwarnings("ignore")

from abojani_insight.features.half_year import load_feature_matrix
from abojani_insight.services.backtest import backtest_financials

METHODS = ["drift", "ols", "ridge", "lightgbm", "tabpfn", "srmr", "varx"]


def _mae(ticker: str, target: str, method: str) -> float | None:
    try:
        return backtest_financials(ticker, target, method=method).get("mae")
    except Exception:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Backtest every model vs drift")
    parser.add_argument("--target", default="net_profit",
                        choices=["net_profit", "profit_before_tax"])
    args = parser.parse_args()
    target = args.target
    tickers = sorted(load_feature_matrix()["ticker"].unique())

    print(f"target = {target}   (benchmark = drift; MAE in KES millions, lower is better)\n")
    head = f"{'ticker':6}  " + "  ".join(f"{m:>9}" for m in METHODS)
    print(head)
    print("-" * len(head))

    wins = {m: 0 for m in METHODS}
    scored = {m: 0 for m in METHODS}
    for ticker in tickers:
        maes = {m: _mae(ticker, target, m) for m in METHODS}
        drift = maes["drift"]
        cells = []
        for m in METHODS:
            v = maes[m]
            cells.append("      n/a" if v is None else f"{v:9.0f}")
            if v is not None and drift is not None and m != "drift":
                scored[m] += 1
                if v <= drift:
                    wins[m] += 1
        print(f"{ticker:6}  " + "  ".join(cells))

    print("-" * len(head))
    print("models beating drift (wins / tickers scored):")
    for m in METHODS:
        if m == "drift":
            continue
        print(f"  {m:9} {wins[m]}/{scored[m]}" + ("   (unavailable)" if scored[m] == 0 else ""))


if __name__ == "__main__":
    main()
