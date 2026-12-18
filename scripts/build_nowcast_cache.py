"""Precompute the live nowcast belief for every ticker → data/nowcast_cache.json.

This is the job the scheduled recompute runs (see DEPLOY.md → "Live nowcast via a
scheduled recompute"). It refreshes nothing by itself — run `scripts/refresh_daily.py`
first to bring the numeric series current — it just fits the quantile nowcast on all
reported history and writes each ticker's current-half belief (direction, P(down),
downside, interval) to a small JSON the web tier serves statically.

Method defaults to **tabpfn_quantile** (the best turn-catcher) and falls back to
**lightgbm_quantile** if TabPFN/torch isn't available in this environment, so the same
script works both in a torch-equipped worker and a slim box.

Usage:
  poetry run python scripts/build_nowcast_cache.py [--method ...] [--threshold 0.40]
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

_OUT = Path(__file__).resolve().parents[1] / "data" / "nowcast_cache.json"
TARGETS = ("net_profit", "profit_before_tax")


def _compute(method: str, threshold: float) -> dict:
    from abojani_insight.services.nowcast_live import load_live_nowcast

    out: dict = {"built_at": datetime.now(timezone.utc).isoformat(), "method": method,
                 "pdown_threshold": threshold, "targets": {}}
    for target in TARGETS:
        r = load_live_nowcast(target=target, method=method, pdown_threshold=threshold)
        out["targets"][target] = r
        out.setdefault("as_of", r.get("as_of"))
        out["stale_sources"] = r.get("stale_sources", [])
    return out


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv()  # read .env locally (keys, DATABASE_URL); no-op on Render's real env
    ap = argparse.ArgumentParser()
    ap.add_argument("--method", default="tabpfn_quantile")
    ap.add_argument("--threshold", type=float, default=0.40)
    ap.add_argument("--out", default=str(_OUT))
    args = ap.parse_args()

    method = args.method
    try:
        payload = _compute(method, args.threshold)
    except Exception as exc:  # torch/TabPFN unavailable → documented fallback
        if method == "tabpfn_quantile":
            print(f"tabpfn_quantile unavailable ({type(exc).__name__}: {exc}); "
                  f"falling back to lightgbm_quantile @0.30")
            method = "lightgbm_quantile"
            payload = _compute(method, 0.30)
        else:
            raise

    Path(args.out).write_text(json.dumps(payload, indent=2))
    # Hand off to the shared store: Postgres when DATABASE_URL is set (cron → web),
    # else the JSON we just wrote is itself the store (Path A).
    from abojani_insight.services import beliefs_store
    backend = "json"
    if beliefs_store.postgres_enabled():
        beliefs_store.save_to_postgres(payload)
        backend = "postgres"
    n = sum(len(t["beliefs"]) for t in payload["targets"].values())
    print(f"wrote {args.out}  (method={method}, as_of={payload.get('as_of')}, "
          f"{n} beliefs, stale={payload.get('stale_sources')}, store={backend})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
