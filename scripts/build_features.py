"""Build and inspect the half-year feature matrix (in-memory; no DB table).

Usage:
    poetry run python scripts/build_features.py [--out path.csv]

Prints the matrix shape, per-ticker row counts, the training/inference split,
and per-column null coverage. With --out, dumps the full matrix to CSV.
"""

from __future__ import annotations

import argparse

from abojani_insight.features.half_year import (
    INFERENCE_FLAG,
    feature_columns,
    load_feature_matrix,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the half-year feature matrix")
    parser.add_argument("--out", help="write the full matrix to this CSV path")
    args = parser.parse_args()

    matrix = load_feature_matrix()
    feats = feature_columns(matrix)
    n_inf = int(matrix[INFERENCE_FLAG].sum())

    print(f"rows: {len(matrix)}  (training: {len(matrix) - n_inf}, inference: {n_inf})")
    print(f"feature columns: {len(feats)}")
    print()

    print("per-ticker rows (train / inference):")
    for ticker, grp in matrix.groupby("ticker", sort=True):
        inf = int(grp[INFERENCE_FLAG].sum())
        print(f"  {ticker:6} {len(grp) - inf:>3} / {inf}")
    print()

    train = matrix[~matrix[INFERENCE_FLAG]]
    print("feature null coverage over training rows (null% — only nonzero shown):")
    denom = max(len(train), 1)
    nulls = sorted(
        ((c, train[c].isna().mean()) for c in feats),
        key=lambda kv: kv[1],
        reverse=True,
    )
    for col, frac in nulls:
        if frac > 0:
            print(f"  {col:28} {frac * 100:5.1f}%  ({int(frac * denom)}/{denom})")

    if args.out:
        matrix.to_csv(args.out, index=False)
        print(f"\nwrote {len(matrix)} rows x {matrix.shape[1]} cols -> {args.out}")


if __name__ == "__main__":
    main()
