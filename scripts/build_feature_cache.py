from __future__ import annotations

"""Precompute the half-year feature matrix and pickle it to data/feature_matrix.pkl.

Shipped in the deploy image so small instances load a ~200 KB file instead of
rebuilding the matrix from ~120k daily rows at request time (the /context and
/backtest endpoints otherwise OOM/timeout on a 512 MB free tier). Re-run after
any data reload; scripts/load_financials.py calls this automatically.
"""

from abojani_insight.features.half_year import save_feature_matrix


def main() -> None:
    dest = save_feature_matrix()
    import pandas as pd

    payload = pd.read_pickle(dest)
    print(f"wrote {dest} ({len(payload['matrix'])} rows)")


if __name__ == "__main__":
    main()
