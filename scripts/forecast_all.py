"""Show every forecaster's prediction for one ticker, side by side.

Usage:
    poetry run python scripts/forecast_all.py SCOM net_profit

Each model is run independently and prints its point estimate, interval, and
(where available) top drivers.
"""

from __future__ import annotations

import argparse
import warnings

warnings.filterwarnings("ignore")

from abojani_insight.services.forecast import financials_forecast

METHODS = ["drift", "repeat_last", "ols", "ridge", "lightgbm", "tabpfn", "srmr", "varx"]


def main() -> None:
    parser = argparse.ArgumentParser(description="All forecasters for one ticker")
    parser.add_argument("ticker")
    parser.add_argument("target", nargs="?", default="net_profit",
                        choices=["net_profit", "profit_before_tax"])
    args = parser.parse_args()

    print(f"{args.ticker.upper()} / {args.target}  (KES millions)\n")
    print(f"{'method':12}  {'point':>10}  {'low':>10}  {'high':>10}  drivers")
    print("-" * 74)
    for m in METHODS:
        try:
            f = financials_forecast(args.ticker, args.target, method=m)
        except Exception as exc:
            print(f"{m:12}  {'error':>10}  {type(exc).__name__}")
            continue
        if f.point_estimate is None:
            print(f"{m:12}  {'n/a':>10}")
            continue
        lo, hi = f.expected_range
        drv = ", ".join(n for n, _ in (f.drivers or [])[:3]) if f.drivers else ""
        print(f"{m:12}  {f.point_estimate:10.0f}  {lo:10.0f}  {hi:10.0f}  {drv}")
        print(f"{'':12}  -> {f.method}")


if __name__ == "__main__":
    main()
