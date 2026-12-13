"""FRED (St. Louis Fed) connector — US/global macro for Domain 7.

Fetches observations for a FRED series and returns ``(date, value)`` points.
The connector never touches the DB; a script/endpoint bridges fetch → the
existing ``ingest_policy_rates`` with ``source="fred"``.

Series catalogue maps FRED series ids to our ``policy_rates_daily`` series
names (what the feature builder's ``gm_*`` features read) and units.
"""

from __future__ import annotations

from dataclasses import dataclass

import requests

# FRED series id -> (our series name, unit). The series names are what the
# half-year feature builder maps to gm_* features.
FRED_SERIES: dict[str, tuple[str, str]] = {
    "FEDFUNDS": ("US_FEDFUNDS", "percent"),      # effective federal funds rate
    "DGS10": ("US_DGS10", "percent"),            # 10-year treasury yield
    "DCOILBRENTEU": ("BRENT_OIL", "usd_per_bbl"),  # Brent crude, USD/barrel
    "DTWEXBGS": ("USD_INDEX", "index"),          # broad trade-weighted USD index
}

DEFAULT_OBSERVATION_START = "2006-01-01"


@dataclass(frozen=True)
class FredSeries:
    series_id: str
    series: str
    unit: str
    data: list[tuple[str, float]]  # (date, value) pairs, missing points dropped


def _parse_fred_json(payload: dict) -> list[tuple[str, float]]:
    """Extract ``(date, value)`` pairs; skip FRED's ``"."`` missing marker."""
    points: list[tuple[str, float]] = []
    for obs in payload.get("observations", []):
        date = obs.get("date")
        raw = obs.get("value")
        if not date or raw is None or raw == ".":
            continue
        try:
            points.append((date, float(raw)))
        except (TypeError, ValueError):
            continue
    return points


def fetch_fred_series(
    series_id: str,
    api_key: str,
    base_url: str = "https://api.stlouisfed.org/fred",
    observation_start: str = DEFAULT_OBSERVATION_START,
) -> FredSeries:
    """Fetch one FRED series' observations as a :class:`FredSeries`."""
    series_name, unit = FRED_SERIES.get(series_id, (series_id, "unknown"))
    response = requests.get(
        f"{base_url}/series/observations",
        params={
            "series_id": series_id,
            "api_key": api_key,
            "file_type": "json",
            "observation_start": observation_start,
        },
        timeout=30,
    )
    response.raise_for_status()
    points = _parse_fred_json(response.json())
    return FredSeries(series_id=series_id, series=series_name, unit=unit, data=points)
