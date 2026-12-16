"""Print the live same-half nowcast belief for every ticker (Phase 5 step 3).

The running belief about each ticker's CURRENT, in-progress half, as of the freshest
daily data present. Run after `scripts/refresh_daily.py`.

Usage: poetry run python scripts/live_nowcast.py [--target net_profit]
       [--method lightgbm_quantile|tabpfn_quantile|seasonal] [--threshold 0.35]
"""

from __future__ import annotations

import argparse


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="net_profit")
    ap.add_argument("--method", default="lightgbm_quantile")
    ap.add_argument("--threshold", type=float, default=0.35)
    args = ap.parse_args()

    from abojani_insight.services.nowcast_live import load_live_nowcast

    r = load_live_nowcast(target=args.target, method=args.method,
                          pdown_threshold=args.threshold)
    print(f"\nLive nowcast — {args.target} via {args.method} "
          f"(P(down)≥{args.threshold})")
    print(f"as of {r['as_of']}  |  stale markers: {', '.join(r['stale_sources']) or 'none'}\n")
    if not r["beliefs"]:
        print("No in-progress halves to nowcast.")
        return 0
    quant = "p_down" in r["beliefs"][0]
    head = f"{'tkr':5} {'half_end':11} {'f':>4} {'dir':4}"
    head += f" {'P(dn)':>6} {'prior':>10} {'point':>10} {'downside':>10}" if quant else f" {'prior':>10} {'point':>10}"
    print(head)
    print("-" * len(head))
    for b in sorted(r["beliefs"], key=lambda x: -x.get("p_down", 0)):
        line = f"{b['ticker']:5} {b['half_end']:11} {b['elapsed_fraction']:.2f} {b['direction']:4}"
        if quant:
            line += (f" {b.get('p_down', 0):6.2f} {b['prior_level']:10.0f} "
                     f"{b['point_level']:10.0f} {b.get('downside_level', float('nan')):10.0f}")
        else:
            line += f" {b['prior_level']:10.0f} {b['point_level']:10.0f}"
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
