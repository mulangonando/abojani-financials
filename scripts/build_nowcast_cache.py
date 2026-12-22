"""Precompute the live nowcast beliefs for every ticker → data/nowcast_cache.json.

This is the job the scheduled recompute runs (see DEPLOY.md → "Live nowcast via a
scheduled recompute"). It refreshes nothing by itself — run `scripts/refresh_daily.py`
first to bring the numeric series current — it just fits the nowcast on all reported
history and writes each ticker's current-half belief (direction, P(down), downside,
interval) to a small JSON / Postgres row the web tier serves statically.

Three methods are computed side by side, mirroring the forecast dashboard's
AI / ML / benchmark framing:

* ``tabpfn_quantile`` — the **AI** model (best turn-catcher), the primary belief.
* ``lightgbm_quantile`` — the **ML** model, a cross-check.
* ``seasonal`` — the **benchmark** (per-company seasonal mean growth; the same-half
  analog of the forecast's Drift baseline — a point estimate, no P(down)/interval).

P(down) thresholds are tuned per model (TabPFN's P(down) runs on a higher scale than
LightGBM's). A method that can't run in this environment (e.g. TabPFN without torch on
a slim box) is skipped, so the same script works on a torch-equipped machine and a
slim one — whatever computes gets stored.

Usage:
  poetry run python scripts/build_nowcast_cache.py [--out PATH]
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

_OUT = Path(__file__).resolve().parents[1] / "data" / "nowcast_cache.json"
TARGETS = ("net_profit", "profit_before_tax")

# The primary belief and the benchmark, by name (so the web can label them without
# hard-coding). seasonal is the same-half benchmark (point, no P(down)).
PRIMARY = "tabpfn_quantile"
BENCHMARK = "seasonal"

# (method, pdown_threshold) — threshold tuned per model off the up-biased 0.5
# default; None for the point benchmark. See directional_results.md.
METHODS: tuple[tuple[str, float | None], ...] = (
    ("tabpfn_quantile", 0.40),
    ("lightgbm_quantile", 0.30),
    ("seasonal", None),
)


def _compute_method(method: str, threshold: float | None):
    """Return ``({"pdown_threshold", "targets": {target: belief}}, as_of, stale)``."""
    from abojani_insight.services.nowcast_live import load_live_nowcast

    kw = {} if threshold is None else {"pdown_threshold": threshold}
    targets: dict = {}
    as_of = None
    stale: list[str] = []
    for target in TARGETS:
        r = load_live_nowcast(target=target, method=method, **kw)
        targets[target] = r
        as_of = as_of or r.get("as_of")
        stale = r.get("stale_sources", stale)
    return {"pdown_threshold": threshold, "targets": targets}, as_of, stale


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv()  # read .env locally (keys, DATABASE_URL); no-op on Render's real env
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(_OUT))
    args = ap.parse_args()

    methods: dict = {}
    as_of = None
    stale: list[str] = []
    for method, threshold in METHODS:
        try:
            block, m_as_of, m_stale = _compute_method(method, threshold)
        except Exception as exc:  # e.g. TabPFN/torch unavailable on a slim box
            print(f"skip {method} ({type(exc).__name__}: {exc})")
            continue
        methods[method] = block
        as_of = as_of or m_as_of
        stale = m_stale or stale

    if not methods:
        print("no nowcast methods could be computed")
        return 1

    payload = {
        "built_at": datetime.now(timezone.utc).isoformat(),
        "as_of": as_of,
        "stale_sources": stale,
        "primary": PRIMARY if PRIMARY in methods else next(iter(methods)),
        "benchmark": BENCHMARK if BENCHMARK in methods else None,
        "methods": methods,
    }

    Path(args.out).write_text(json.dumps(payload, indent=2))
    # Hand off to the shared store: Postgres when DATABASE_URL is set (local/worker
    # recompute → web), else the JSON we just wrote is itself the store (Path A).
    from abojani_insight.services import beliefs_store

    backend = "json"
    if beliefs_store.postgres_enabled():
        beliefs_store.save_to_postgres(payload)
        backend = "postgres"
    n = sum(
        len(t["beliefs"])
        for mb in methods.values()
        for t in mb["targets"].values()
    )
    print(
        f"wrote {args.out}  (methods={list(methods)}, as_of={as_of}, "
        f"{n} beliefs, stale={stale}, store={backend})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
