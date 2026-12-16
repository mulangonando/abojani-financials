from __future__ import annotations

import numpy as np
import pandas as pd

from abojani_insight.features.nowcast import (
    INFERENCE_FLAG,
    FeatureSources,
    build_nowcast_matrix,
    feature_columns,
)
from abojani_insight.services.direction import directional_metrics_from_growth, pool_counts


def _financials() -> pd.DataFrame:
    # One ticker, four consecutive jun-convention halves (H1 ends Jun, H2 Dec).
    return pd.DataFrame([
        {"ticker": "TEST", "period_start": "2021-01-01", "period_end": "2021-06-30",
         "net_profit": 100.0, "profit_before_tax": 150.0, "revenue": 1000.0},
        {"ticker": "TEST", "period_start": "2021-07-01", "period_end": "2021-12-31",
         "net_profit": 120.0, "profit_before_tax": 180.0, "revenue": 1100.0},
        {"ticker": "TEST", "period_start": "2022-01-01", "period_end": "2022-06-30",
         "net_profit": 90.0, "profit_before_tax": 140.0, "revenue": 1050.0},
        {"ticker": "TEST", "period_start": "2022-07-01", "period_end": "2022-12-31",
         "net_profit": 150.0, "profit_before_tax": 200.0, "revenue": 1200.0},
    ])


def _empty_sources() -> FeatureSources:
    return FeatureSources(
        fx=pd.DataFrame(columns=["pair", "date", "rate"]),
        equity=pd.DataFrame(columns=["ticker", "date", "value", "volume"]),
        index=pd.DataFrame(columns=["index_code", "date", "value"]),
        policy=pd.DataFrame(columns=["series", "date", "value"]),
        events=pd.DataFrame(columns=["event_type", "decision_date", "delta"]),
    )


def _fx_sources(rows: list[tuple[str, float]]) -> FeatureSources:
    s = _empty_sources()
    fx = pd.DataFrame([{"pair": "USDKES", "date": d, "rate": r} for d, r in rows])
    return FeatureSources(fx=fx, equity=s.equity, index=s.index, policy=s.policy, events=s.events)


class TestNowcastMatrix:
    def test_target_is_same_half_growth(self) -> None:
        m = build_nowcast_matrix(_financials(), _empty_sources(), snapshots=(1.0,),
                                 today="2099-01-01")
        # half ending 2021-12-31: g = (120 - 100)/|100| = 0.20
        row = m[(m["period_end"] == "2021-12-31")].iloc[0]
        assert abs(float(row["target_net_profit_growth"]) - 0.20) < 1e-9
        # half ending 2022-06-30: g = (90 - 120)/|120| = -0.25 (a down half)
        row = m[(m["period_end"] == "2022-06-30")].iloc[0]
        assert abs(float(row["target_net_profit_growth"]) - (-0.25)) < 1e-9

    def test_own_result_is_not_a_feature(self) -> None:
        m = build_nowcast_matrix(_financials(), _empty_sources(), today="2099-01-01")
        cols = feature_columns(m)
        # the half's own reported figure must never be a model input (no leakage)
        assert not any(c.startswith("cur_") for c in cols)
        assert not any(c.startswith("target_") for c in cols)
        # but prior-half anchors are present
        assert "net_profit_lag1" in cols
        assert "net_profit_seasonal_growth" in cols

    def test_anchor_constant_across_snapshots_markers_vary(self) -> None:
        # FX rises monotonically through H1 2022 so the partial-window mean grows
        # with elapsed fraction; the anchor (prior-half level) stays fixed.
        fx = [(f"2022-0{mo}-15", 100.0 + mo) for mo in range(1, 7)]
        m = build_nowcast_matrix(_financials(), _fx_sources(fx), today="2099-01-01")
        sub = m[m["period_end"] == "2022-06-30"].sort_values("elapsed_fraction")
        assert len(sub) == 6
        assert sub["net_profit_lag1"].nunique() == 1          # anchor constant
        assert float(sub["net_profit_lag1"].iloc[0]) == 120.0  # = prior half result
        # partial FX mean strictly increases as more of the rising window is seen
        means = sub["fx_USDKES_mean"].to_numpy(dtype=float)
        assert np.all(np.diff(means) > 0)

    def test_no_leakage_markers_use_only_data_up_to_as_of(self) -> None:
        # A late-half FX spike (Jun) must not appear in an early snapshot (~Jan).
        fx = [("2022-01-10", 100.0), ("2022-06-25", 999.0)]
        m = build_nowcast_matrix(_financials(), _fx_sources(fx), snapshots=(1 / 6, 1.0),
                                 today="2099-01-01")
        sub = m[m["period_end"] == "2022-06-30"].sort_values("elapsed_fraction")
        early = sub.iloc[0]   # f≈0.17, as-of ≈ 2022-02
        late = sub.iloc[-1]   # f=1.0, as-of = 2022-06-30
        # early window sees only the Jan point (one obs → mean 100, no spike)
        assert float(early["fx_USDKES_mean"]) == 100.0
        # the full window sees the Jun spike → mean pulled well above 100
        assert float(late["fx_USDKES_mean"]) > 500.0

    def test_latest_reported_half_is_not_inference(self) -> None:
        # Every half has a reported result, so none is a live inference row.
        m = build_nowcast_matrix(_financials(), _empty_sources(), today="2099-01-01")
        assert int(m[INFERENCE_FLAG].sum()) == 0


class TestGrowthDirectionScoring:
    def test_scores_sign_and_reversal(self) -> None:
        # up, up (continuation), down (reversal); predictions get the first two
        # right and miss the turn.
        series = [
            {"period_end": "2021-06-30", "g_actual": 0.1, "g_pred": 0.05},
            {"period_end": "2021-12-31", "g_actual": 0.2, "g_pred": 0.10},
            {"period_end": "2022-06-30", "g_actual": -0.3, "g_pred": 0.15},
        ]
        m = directional_metrics_from_growth(series)
        assert m["n_scored"] == 3
        assert m["up_accuracy"] == 1.0
        assert m["down_accuracy"] == 0.0
        assert m["reversal_recall"] == 0.0
        assert m["counts"]["reversal_n"] == 1

    def test_flat_growth_skipped(self) -> None:
        series = [
            {"period_end": "a", "g_actual": 0.0, "g_pred": 0.1},  # flat → skipped
            {"period_end": "b", "g_actual": 0.2, "g_pred": 0.1},  # up hit
        ]
        m = directional_metrics_from_growth(series)
        assert m["n_scored"] == 1
        assert m["directional_accuracy"] == 1.0

    def test_pool_counts_compatible(self) -> None:
        a = directional_metrics_from_growth([{"period_end": "a", "g_actual": 0.1, "g_pred": 0.1}])
        b = directional_metrics_from_growth([{"period_end": "a", "g_actual": -0.1, "g_pred": 0.1}])
        pooled = pool_counts([a, b])
        assert pooled["n_scored"] == 2
        assert pooled["directional_accuracy"] == 0.5
