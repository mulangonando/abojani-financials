"""Validate a candidate FX source against our CBK indicative history (Phase 5).

Usage (loads .env, so put the key there — never pass it on the command line):
    poetry run python scripts/validate_fx_source.py

Pulls full-history daily FX for the candidate source, aligns to our stored CBK
``source='historical'`` series day-by-day, and reports level correlation + the recent
(2022+) gap and per-pair calibration factor (CBK ≈ source × factor). Adopt the source only
if the gap is a stable, same-sign, tight-scatter bias — the same bar used for Yahoo.
"""

from __future__ import annotations

import os
import sqlite3
import sys

import pandas as pd
from dotenv import load_dotenv


def _cbk(db: str, pair: str) -> pd.DataFrame:
    c = sqlite3.connect(db)
    df = pd.DataFrame(
        c.execute("SELECT date, rate FROM fx_rates_daily WHERE pair=? AND source='historical' "
                  "ORDER BY date", (pair,)).fetchall(), columns=["date", "cbk"])
    df["date"] = pd.to_datetime(df["date"])
    return df


def main() -> int:
    load_dotenv()
    db = os.getenv("ABOJANI_DB_PATH", "data/abojani.db")
    from abojani_insight.connectors.alpha_vantage_fx import fetch_av_fx_rates

    pairs = ["USDKES", "EURKES", "GBPKES"]
    try:
        raw = fetch_av_fx_rates(pairs, outputsize="full", apply_calibration=False)
    except Exception as exc:  # noqa: BLE001
        print(f"fetch failed: {exc}")
        return 1

    src = pd.DataFrame(raw)
    src["date"] = pd.to_datetime(src["date"])
    print(f"{'pair':7} {'overlap':>7} {'corr':>7} {'2022+ gap':>10} {'std':>6} {'CBK=src x':>11}")
    print("-" * 56)
    for pair in pairs:
        cbk = _cbk(db, pair)
        s = src[src["pair"] == pair][["date", "rate"]].rename(columns={"rate": "src"})
        m = cbk.merge(s, on="date", how="inner")
        if m.empty:
            print(f"{pair:7} {'no overlap':>7}")
            continue
        m["pct"] = (m["src"] - m["cbk"]) / m["cbk"] * 100
        recent = m[m["date"] >= "2022-01-01"]
        factor = (recent["cbk"] / recent["src"]).mean() if not recent.empty else float("nan")
        print(f"{pair:7} {len(m):7d} {m['cbk'].corr(m['src']):7.4f} "
              f"{recent['pct'].mean():9.2f}% {recent['pct'].std():6.2f} {factor:11.5f}")
    print("\nAdopt iff corr≈1, gap same-sign & tight (std<~1%). Then set AV_CALIBRATION "
          "in connectors/alpha_vantage_fx.py and wire fx_alphavantage_fallback into refresh_daily.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
