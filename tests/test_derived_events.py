from __future__ import annotations

from abojani_insight.ingest.derived_events import events_from_rate_series


def test_one_event_per_change_with_delta_and_tone() -> None:
    points = [
        ("2008-01-01", 9.0),   # baseline, no event
        ("2008-03-01", 9.0),   # unchanged, no event
        ("2008-06-01", 10.0),  # +1.0 hawkish
        ("2008-09-01", 8.5),   # -1.5 dovish
    ]
    events = events_from_rate_series(points, "policy_rate_cbr", "KE_CBR")
    assert len(events) == 2

    hike = events[0]
    assert hike.decision_date == "2008-06-01"
    assert hike.value == 10.0
    assert hike.delta == 1.0
    assert hike.tone == "hawkish"
    assert hike.event_type == "policy_rate_cbr"
    # distinct source_url/raw_text keep the events UNIQUE key unique
    assert hike.source_url == "derived:KE_CBR"
    assert "9.0->10.0" in hike.raw_text

    cut = events[1]
    assert cut.decision_date == "2008-09-01"
    assert abs(cut.delta - (-1.5)) < 1e-9
    assert cut.tone == "dovish"


def test_no_event_before_first_observation() -> None:
    assert events_from_rate_series([("2010-01-01", 7.0)], "policy_rate_cbr", "KE_CBR") == []
    assert events_from_rate_series([], "policy_rate_cbr", "KE_CBR") == []
