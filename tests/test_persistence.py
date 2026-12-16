from __future__ import annotations

from abojani_insight.features.persistence import (
    persistence_features,
    persistence_feature_names,
)
from abojani_insight.reference.curated_events import CURATED, events_for


class TestPersistenceFeatures:
    def test_regime_active_and_frac_inside_regime(self) -> None:
        # A half fully inside the 2016 rate-cap regime → active, full fraction.
        f = persistence_features("KCB", "2018-01-01", "2018-06-30")
        assert f["regime_rate_cap_active"] == 1.0
        assert f["regime_rate_cap_active_frac"] == 1.0

    def test_regime_carries_forward_and_captures_within_half_transition(self) -> None:
        # Repeal is 2019-11-07. As-of before it → still active (carried from a prior
        # half); as-of after → inactive, but the elapsed fraction still spent part of
        # the half under the cap (the flow/transition).
        pre = persistence_features("KCB", "2019-07-01", "2019-10-01")
        post = persistence_features("KCB", "2019-07-01", "2019-12-31")
        assert pre["regime_rate_cap_active"] == 1.0
        assert post["regime_rate_cap_active"] == 0.0
        assert 0.0 < post["regime_rate_cap_active_frac"] < 1.0

    def test_as_of_safety_future_regime_not_seen(self) -> None:
        # Before the rate cap took effect (2016-09-14), it must read inactive.
        f = persistence_features("KCB", "2016-01-01", "2016-06-30")
        assert f["regime_rate_cap_active"] == 0.0
        assert f["regime_rate_cap_active_frac"] == 0.0

    def test_company_scope_only_applies_to_its_ticker(self) -> None:
        scom = persistence_features("SCOM", "2023-01-01", "2023-06-30")
        kcb = persistence_features("KCB", "2023-01-01", "2023-06-30")
        assert scom["regime_scom_ethiopia_active"] == 1.0
        assert kcb["regime_scom_ethiopia_active"] == 0.0  # inactive, not missing

    def test_election_days_since_and_year_flag(self) -> None:
        # 2022 general election was 2022-08-09.
        f = persistence_features("KCB", "2022-07-01", "2022-12-31")
        assert f["evt_election_days_since"] == 144.0  # Aug 9 → Dec 31
        assert f["evt_election_year_flag"] == 1.0
        # a non-election year, long after → capped days_since, flag off
        g = persistence_features("KCB", "2024-07-01", "2024-12-31")
        assert g["evt_election_year_flag"] == 0.0

    def test_schema_is_ticker_invariant(self) -> None:
        names = set(persistence_feature_names())
        for t in ("SCOM", "KCB", "EABL"):
            assert set(persistence_features(t, "2020-01-01", "2020-06-30")) == names

    def test_events_for_filters_by_scope(self) -> None:
        assert all(e.scope in ("macro", "SCOM") for e in events_for("SCOM"))
        assert all(e.scope == "macro" for e in events_for("KCB"))
        assert len(events_for("SCOM")) > len(events_for("KCB"))  # SCOM adds Ethiopia
