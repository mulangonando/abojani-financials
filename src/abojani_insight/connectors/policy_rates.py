from __future__ import annotations

from dataclasses import dataclass

import requests


@dataclass(frozen=True)
class PolicyRateSeries:
    source: str
    series: str
    unit: str | None
    data: list[tuple[str, float]]


def fetch_ecb_series(series_key: str, base_url: str) -> PolicyRateSeries:
    url = f"{base_url}/data/{series_key}"
    response = requests.get(url, params={"format": "sdmx-json"}, timeout=30)
    response.raise_for_status()
    data = response.json()
    points = _parse_sdmx_json(data)
    return PolicyRateSeries(source="ecb", series=series_key, unit=None, data=points)


def fetch_imf_series(series_key: str, base_url: str) -> PolicyRateSeries:
    url = f"{base_url}/CompactData/IFS/{series_key}"
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    data = response.json()
    points = _parse_imf_compact(data)
    return PolicyRateSeries(source="imf", series=series_key, unit=None, data=points)


def _parse_sdmx_json(data: dict) -> list[tuple[str, float]]:
    datasets = data.get("dataSets", [])
    if not datasets:
        return []
    series_data = datasets[0].get("series", {})
    if not series_data:
        return []

    series_key = next(iter(series_data))
    series = series_data[series_key]
    observations = series.get("observations", {})

    obs_dims = data.get("structure", {}).get("dimensions", {}).get("observation", [])
    if not obs_dims:
        return []
    time_values = [item.get("id") for item in obs_dims[0].get("values", [])]

    points: list[tuple[str, float]] = []
    for idx_str, value_list in observations.items():
        try:
            idx = int(idx_str)
        except ValueError:
            continue
        if idx >= len(time_values):
            continue
        time_id = time_values[idx]
        if not value_list:
            continue
        try:
            value = float(value_list[0])
        except (TypeError, ValueError):
            continue
        points.append((time_id, value))
    return points


def _parse_imf_compact(data: dict) -> list[tuple[str, float]]:
    dataset = data.get("CompactData", {}).get("DataSet")
    if not dataset:
        return []
    series = dataset.get("Series")
    if not series:
        return []

    obs = series.get("Obs") if isinstance(series, dict) else None
    if obs is None:
        return []
    observations = obs if isinstance(obs, list) else [obs]

    points: list[tuple[str, float]] = []
    for item in observations:
        time_id = item.get("@TIME_PERIOD")
        value_str = item.get("@OBS_VALUE")
        if not time_id or value_str is None:
            continue
        try:
            value = float(value_str)
        except (TypeError, ValueError):
            continue
        points.append((time_id, value))
    return points
