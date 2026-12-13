"""Faithful SUR / VARX(1) / Shared-Regime Markov forecast for Safaricom.

A near-verbatim run of the user's `stock_predictor` multivariate system, reading
SCOM financials + daily USD/KES from our DB. Jointly forecasts the next half's
revenue (TotalRev) and net profit (SharesRev).

Usage:
    poetry run python scripts/safaricom_models.py
"""

from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

from abojani_insight.services.safaricom_multivariate import TARGETS, forecast_all


def _fmt(v: float) -> str:
    return f"{v:,.0f}"


def main() -> None:
    out = forecast_all()
    print("Safaricom joint forecast — faithful SUR / VARX / SRMR port")
    print(f"next period: {out['label']}   (fitted on {out['n_periods']} SCOM half-years)")
    print("targets: TotalRev = revenue, SharesRev = net_profit   (KES millions)\n")

    header = f"{'model':8}  " + "  ".join(f"{t:>14}" for t in TARGETS)
    print(header)
    print("-" * len(header))
    for model in ("SUR", "VARX", "SRMR"):
        res = out.get(model, {})
        if "error" in res:
            print(f"{model:8}  {res['error']}")
            continue
        cells = "  ".join(f"{_fmt(res[t]):>14}" for t in TARGETS)
        print(f"{model:8}  {cells}")

    print("\nNote: our DB's USD/KES starts 2016, so FX-complete periods are fewer")
    print("than the original's 2008 CSV. VARX/SRMR need ≥6 such periods or report why.")


if __name__ == "__main__":
    main()
