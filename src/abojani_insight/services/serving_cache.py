from __future__ import annotations

"""Static serving cache for the compute-heavy endpoints.

The walk-forward backtest and the model-comparison fit models live, which
saturates a 0.1-CPU free instance and makes concurrent requests (even light
ones) time out -> 502. The data is static, so these responses are deterministic:
we precompute them (scripts/build_serving_cache.py, shipped as
data/serving_cache.pkl) and the routes return the cached JSON instead of
recomputing. Keyed by (endpoint, ticker, target[, method]) + the DB fingerprint,
so a stale cache (data changed) is ignored and the route falls back to live.

Set ABOJANI_DISABLE_SERVING_CACHE=1 to bypass (used while building the cache).
"""

import os
from pathlib import Path

import pandas as pd

# The slim deploy offers exactly these; precompute their heavy responses.
DEPLOY_METHODS = ("drift", "repeat_last", "ridge", "ols", "elasticnet")

_PICKLE = Path(__file__).resolve().parents[3] / "data" / "serving_cache.pkl"
_STATE: dict = {"loaded": False, "fresh": None, "fingerprint": None, "data": {}}


def backtest_key(ticker: str, target: str, method: str) -> str:
    return f"backtest|{ticker.upper()}|{target}|{method}"


def compare_key(ticker: str, target: str) -> str:
    return f"compare|{ticker.upper()}|{target}"


def _current_fingerprint():
    from abojani_insight.db import get_conn
    from abojani_insight.features.half_year import _db_fingerprint

    with get_conn() as conn:
        return _db_fingerprint(conn)


def _load() -> None:
    if _STATE["loaded"]:
        return
    _STATE["loaded"] = True
    if os.getenv("ABOJANI_DISABLE_SERVING_CACHE"):
        _STATE["fresh"] = False
        return
    if not _PICKLE.exists():
        _STATE["fresh"] = False
        return
    try:
        payload = pd.read_pickle(_PICKLE)
        _STATE["fingerprint"] = payload.get("fingerprint")
        _STATE["data"] = payload.get("data", {})
        _STATE["fresh"] = _STATE["fingerprint"] == _current_fingerprint()
    except Exception:
        _STATE["fresh"] = False


def get(key: str):
    """Return the cached response for ``key`` if the cache is fresh, else None."""
    _load()
    if not _STATE["fresh"]:
        return None
    return _STATE["data"].get(key)


def save(data: dict, fingerprint) -> Path:
    pd.to_pickle({"fingerprint": fingerprint, "data": data}, _PICKLE)
    return _PICKLE
