from __future__ import annotations

import numpy as np
import pandas as pd

from abojani_insight.features.nowcast import FeatureSources
from abojani_insight.services.nowcast_live import (
    append_current_half,
    current_half_bounds,
    live_nowcast,
)


def _sources_with_fx(dates_rates):
    fx = pd.DataFrame([{"pair": "USDKES", "date": d, "rate": r} for d, r in dates_rates])
    empty_e = pd.DataFrame(columns=["ticker", "date", "value", "volume"])
    empty_i = pd.DataFrame(columns=["index_code", "date", "value"])
    policy = pd.DataFrame([{"series": "KE_CBR", "date": d, "value": 10.0} for d, _ in dates_rates])
    ev = pd.DataFrame(columns=["event_type", "decision_date", "delta"])
    return FeatureSources(fx=fx, equity=empty_e, index=empty_i, policy=policy, events=ev)


def _financials():
    # a jun-convention-like ticker with several reported H1/H2 halves, latest 2026-06-30
    rows = []
    np_val = 100.0
    for (ps, pe) in [("2024-01-01", "2024-06-30"), ("2024-07-01", "2024-12-31"),
                     ("2025-01-01", "2025-06-30"), ("2025-07-01", "2025-12-31"),
                     ("2026-01-01", "2026-06-30")]:
        rows.append({"ticker": "KCB", "period_start": ps, "period_end": pe,
                     "net_profit": np_val, "profit_before_tax": np_val * 1.4,
                     "revenue": np_val * 8})
        np_val *= 1.05
    return pd.DataFrame(rows)


class TestCurrentHalfBounds:
    def test_jun(self) -> None:
        assert current_half_bounds("jun", "2026-12-16") == ("2026-07-01", "2026-12-31")
        assert current_half_bounds("jun", "2026-03-01") == ("2026-01-01", "2026-06-30")

    def test_dec(self) -> None:
        assert current_half_bounds("dec", "2026-12-16") == ("2026-07-01", "2026-12-31")
        assert current_half_bounds("dec", "2026-03-01") == ("2026-01-01", "2026-06-30")

    def test_sep(self) -> None:
        assert current_half_bounds("sep", "2026-12-16") == ("2026-10-01", "2027-03-31")
        assert current_half_bounds("sep", "2026-05-01") == ("2026-04-01", "2026-09-30")
        assert current_half_bounds("sep", "2027-02-01") == ("2026-10-01", "2027-03-31")


class TestAppendCurrentHalf:
    def test_adds_in_progress_half_once(self) -> None:
        fin = _financials()
        out = append_current_half(fin, "2026-12-16")
        live = out[out["period_end"] == "2026-12-31"]
        assert len(live) == 1
        assert pd.isna(live.iloc[0]["net_profit"])  # unreported → inference target
        # idempotent-ish: if that half were already reported, no duplicate is added
        out2 = append_current_half(out, "2026-12-16")
        assert len(out2[out2["period_end"] == "2026-12-31"]) == 1


class TestLiveNowcast:
    def test_produces_belief_for_current_half(self) -> None:
        fin = _financials()
        # FX present only early in the Jul–Dec half → markers thin, belief leans on anchors
        src = _sources_with_fx([("2026-07-03", 129.0), ("2026-07-08", 130.0)])
        r = live_nowcast(fin, src, method="seasonal", as_of="2026-12-10")
        assert r["as_of"] == "2026-12-10"
        assert "fx" in r["stale_sources"] or r["stale_sources"] == []  # fx lags policy
        assert len(r["beliefs"]) == 1
        b = r["beliefs"][0]
        assert b["ticker"] == "KCB"
        assert b["half_end"] == "2026-12-31"
        assert 0.0 < b["elapsed_fraction"] <= 1.0
        assert b["direction"] in ("up", "down")
        assert b["point_level"] is not None

    def test_no_live_half_when_latest_already_current(self) -> None:
        # as_of inside the latest reported half → nothing in-progress to add
        fin = _financials()
        src = _sources_with_fx([("2026-06-01", 129.0)])
        r = live_nowcast(fin, src, method="seasonal", as_of="2026-06-15")
        assert r["beliefs"] == []
