from __future__ import annotations

import pandas as pd

from abojani_insight.features.half_year import (
    FeatureSources,
    build_feature_matrix,
    feature_columns,
)
from abojani_insight.features import windows as W


class TestWindows:
    def test_mean_and_return(self) -> None:
        df = pd.DataFrame({"date": ["2015-01-05", "2015-06-20"], "rate": [100.0, 110.0]})
        win = W.window_slice(df, "2015-01-01", "2015-06-30")
        assert W.mean_level(win, "rate") == 105.0
        assert abs(W.cumulative_return(win, "rate") - 0.1) < 1e-12

    def test_volatility_constant_growth_is_zero(self) -> None:
        # pct changes are both 0.1 → population std 0.
        df = pd.DataFrame({"date": ["d1", "d2", "d3"], "v": [100.0, 110.0, 121.0]})
        assert W.volatility(df, "v") == 0.0

    def test_level_and_change(self) -> None:
        df = pd.DataFrame({"date": ["d1", "d2"], "v": [10.0, 10.5]})
        level, change = W.level_and_change(df, "v")
        assert level == 10.5
        assert abs(change - 0.5) < 1e-12

    def test_shape_timing_features(self) -> None:
        # Rate rises to a peak mid-window then pulls back by the end.
        df = pd.DataFrame(
            {
                "date": ["2016-01-01", "2016-02-01", "2016-03-01", "2016-04-01"],
                "rate": [100.0, 130.0, 120.0, 110.0],
            }
        )
        win = W.window_slice(df, "2016-01-01", "2016-04-30")
        f = W.shape_timing_features(win, "rate")
        assert set(f) == set(W.SHAPE_TIMING_KEYS)
        assert f["max_minus_start"] == 30.0  # 130 - 100
        assert f["min_minus_start"] == 0.0  # min is the start (100)
        assert f["end_minus_max"] == -20.0  # 110 - 130 (pullback from peak)
        assert f["end_minus_min"] == 10.0  # 110 - 100
        assert f["days_end_minus_max"] == 60.0  # 2016-04-01 minus 2016-02-01
        assert f["std_level"] > 0

    def test_shape_timing_empty_is_all_nan(self) -> None:
        empty = pd.DataFrame({"date": [], "rate": []})
        f = W.shape_timing_features(empty, "rate")
        assert set(f) == set(W.SHAPE_TIMING_KEYS)
        assert all(pd.isna(v) for v in f.values())

    def test_empty_window_is_nan(self) -> None:
        df = pd.DataFrame({"date": ["2020-01-01"], "rate": [100.0]})
        win = W.window_slice(df, "2015-01-01", "2015-06-30")
        assert win.empty
        assert W.mean_level(win, "rate") != W.mean_level(win, "rate")  # NaN


def _financials() -> pd.DataFrame:
    return pd.DataFrame(
        [
            ["T", "2015-01-01", "2015-06-30", 100.0, 120.0, 500.0],
            ["T", "2016-01-01", "2016-06-30", 110.0, 130.0, 520.0],
            ["T", "2017-01-01", "2017-06-30", 130.0, 150.0, 540.0],
        ],
        columns=["ticker", "period_start", "period_end", "net_profit",
                 "profit_before_tax", "revenue"],
    )


def _sources() -> FeatureSources:
    fx = pd.DataFrame(
        [
            ["USDKES", "2015-01-05", 100.0],
            ["USDKES", "2015-06-20", 110.0],
            ["USDKES", "2015-09-01", 9999.0],  # AFTER 2015-H1 window — leakage probe
        ],
        columns=["pair", "date", "rate"],
    )
    empty_eq = pd.DataFrame(columns=["ticker", "date", "value", "volume"])
    empty_idx = pd.DataFrame(columns=["index_code", "date", "value"])
    empty_pol = pd.DataFrame(columns=["series", "date", "value"])
    return FeatureSources(fx=fx, equity=empty_eq, index=empty_idx, policy=empty_pol)


class TestBuildFeatureMatrix:
    def test_target_is_next_period_change(self) -> None:
        m = build_feature_matrix(_financials(), _sources())
        by_end = m.set_index("period_end")
        # 2015H1 → next net_profit 110 - 100 = 10; 2016H1 → 130 - 110 = 20.
        assert by_end.loc["2015-06-30", "target_net_profit_chg"] == 10.0
        assert by_end.loc["2016-06-30", "target_net_profit_chg"] == 20.0

    def test_latest_period_is_inference_with_nan_target(self) -> None:
        m = build_feature_matrix(_financials(), _sources())
        last = m[m["period_end"] == "2017-06-30"].iloc[0]
        assert bool(last["is_inference"]) is True
        assert last["target_net_profit_chg"] != last["target_net_profit_chg"]  # NaN

    def test_lags(self) -> None:
        m = build_feature_matrix(_financials(), _sources())
        row = m[m["period_end"] == "2016-06-30"].iloc[0]
        assert row["cur_net_profit"] == 110.0
        assert row["net_profit_lag1"] == 100.0
        assert row["net_profit_chg_lag1"] == 10.0  # 110 - 100
        first = m[m["period_end"] == "2015-06-30"].iloc[0]
        assert first["net_profit_lag1"] != first["net_profit_lag1"]  # NaN (no prior)

    def test_fx_window_excludes_post_period_spike(self) -> None:
        # The 9999 rate dated 2015-09-01 must NOT leak into the 2015-H1 row.
        m = build_feature_matrix(_financials(), _sources())
        row = m[m["period_end"] == "2015-06-30"].iloc[0]
        assert row["fx_USDKES_mean"] == 105.0  # mean of 100 and 110 only
        assert abs(row["fx_USDKES_ret"] - 0.1) < 1e-12

    def test_feature_columns_exclude_ids_and_targets(self) -> None:
        m = build_feature_matrix(_financials(), _sources())
        feats = feature_columns(m)
        for banned in ("ticker", "period_end", "is_inference", "target_period_end",
                       "target_net_profit_chg"):
            assert banned not in feats
        assert "cur_net_profit" in feats and "fx_USDKES_mean" in feats


def _sources_with_macro_and_events() -> FeatureSources:
    # US Fed funds inside the 2015-H1 window: 0.25 → 0.50 (level 0.50, chg 0.25).
    policy = pd.DataFrame(
        [
            ["US_FEDFUNDS", "2015-01-10", 0.25],
            ["US_FEDFUNDS", "2015-06-20", 0.50],
        ],
        columns=["series", "date", "value"],
    )
    # One CBR decision inside the 2015-H1 window.
    events = pd.DataFrame(
        [["policy_rate_cbr", "2015-03-15", 0.5]],
        columns=["event_type", "decision_date", "delta"],
    )
    empty_eq = pd.DataFrame(columns=["ticker", "date", "value", "volume"])
    empty_idx = pd.DataFrame(columns=["index_code", "date", "value"])
    empty_fx = pd.DataFrame(columns=["pair", "date", "rate"])
    return FeatureSources(fx=empty_fx, equity=empty_eq, index=empty_idx,
                          policy=policy, events=events)


class TestMacroAndEventFeatures:
    def test_global_macro_from_fred_series(self) -> None:
        m = build_feature_matrix(_financials(), _sources_with_macro_and_events())
        row = m[m["period_end"] == "2015-06-30"].iloc[0]
        assert row["gm_us_policy_rate_level"] == 0.50
        assert abs(row["gm_us_policy_rate_chg"] - 0.25) < 1e-12

    def test_cbr_event_window_count_and_recency(self) -> None:
        m = build_feature_matrix(_financials(), _sources_with_macro_and_events())
        row = m[m["period_end"] == "2015-06-30"].iloc[0]
        assert row["evt_count"] == 1.0
        assert row["evt_last_delta"] == 0.5
        # 2015-03-15 → 2015-06-30 is 107 days.
        assert row["evt_days_since"] == 107.0

    def test_event_outside_window_not_counted(self) -> None:
        m = build_feature_matrix(_financials(), _sources_with_macro_and_events())
        # 2016-H1 row: the 2015-03-15 decision is before the window → count 0,
        # but it is still the most-recent prior decision.
        row = m[m["period_end"] == "2016-06-30"].iloc[0]
        assert row["evt_count"] == 0.0
        assert row["evt_last_delta"] == 0.5


class TestFeatureCache:
    def test_fingerprint_changes_and_clear(self) -> None:
        from abojani_insight.features.half_year import (
            _db_fingerprint,
            _MATRIX_CACHE,
            clear_feature_cache,
        )

        class FakeConn:
            def __init__(self, n: int) -> None:
                self.n = n

            def execute(self, _sql: str):
                conn = self

                class Cur:
                    def fetchone(self):
                        return (conn.n, "2026-03-31")

                return Cur()

        fp1 = _db_fingerprint(FakeConn(10))
        fp2 = _db_fingerprint(FakeConn(11))
        assert fp1 != fp2  # a new row flips the fingerprint

        clear_feature_cache()
        assert _MATRIX_CACHE["matrix"] is None
        assert _MATRIX_CACHE["fingerprint"] is None

    def test_default_conn_round_trip_is_cached(self) -> None:
        import pytest

        from abojani_insight.features.half_year import (
            clear_feature_cache,
            load_feature_matrix,
        )

        clear_feature_cache()
        try:
            a = load_feature_matrix()
        except Exception:
            pytest.skip("no database available")
        if a.empty:
            pytest.skip("empty database")
        b = load_feature_matrix()
        assert a.shape == b.shape
        assert a is not b  # defensive copy, not the cached object
