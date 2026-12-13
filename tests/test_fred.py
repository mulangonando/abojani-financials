from __future__ import annotations

from abojani_insight.connectors.fred import FRED_SERIES, _parse_fred_json


def test_parse_fred_json_drops_missing_marker() -> None:
    payload = {
        "observations": [
            {"date": "2020-01-01", "value": "1.55"},
            {"date": "2020-01-02", "value": "."},  # FRED missing marker → dropped
            {"date": "2020-01-03", "value": "1.60"},
            {"date": "2020-01-04", "value": ""},    # empty → dropped
        ]
    }
    assert _parse_fred_json(payload) == [("2020-01-01", 1.55), ("2020-01-03", 1.60)]


def test_parse_fred_json_empty() -> None:
    assert _parse_fred_json({}) == []


def test_catalogue_maps_to_gm_series_names() -> None:
    # The series names must match what the feature builder's gm_* features read.
    assert FRED_SERIES["FEDFUNDS"][0] == "US_FEDFUNDS"
    assert FRED_SERIES["DCOILBRENTEU"][0] == "BRENT_OIL"
