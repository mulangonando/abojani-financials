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

# Every model the dashboard serves. These are PRECOMPUTED locally (where the
# heavy libs — torch/TabPFN/LightGBM/statsmodels — and the TabPFN weights live)
# by scripts/build_serving_cache.py and shipped in data/serving_cache.pkl. The
# deployed web box only READS this pickle, so the slim/free image (no torch)
# still serves tabpfn/lightgbm/srmr/varx — the heavy models are never fitted at
# request time on the server. Rebuild the cache after any data reload.
DEPLOY_METHODS = (
    "drift",
    "repeat_last",
    "ridge",
    "elasticnet",
    "ols",
    "lightgbm",
    "tabpfn",
    "srmr",
    "varx",
)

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


def cache_methods() -> tuple:
    """Methods the shipped cache can serve regardless of installed libraries.

    When a fresh cache is present the torch-free deploy can still serve
    tabpfn/lightgbm/srmr/varx (precomputed), so the dashboard offers them.
    Empty when the cache is stale or absent (then only live methods apply).
    """
    _load()
    return DEPLOY_METHODS if _STATE["fresh"] else ()


def save(data: dict, fingerprint) -> Path:
    pd.to_pickle({"fingerprint": fingerprint, "data": data}, _PICKLE)
    return _PICKLE
