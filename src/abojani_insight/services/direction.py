from __future__ import annotations

"""Direction-of-change metrics for the walk-forward backtest.

The MAE/RMSE metrics reward hugging the last level (momentum). To measure
turn-skill — the thing Phase 5 (`directional_modeling.md`) cares about — we score
the *sign* of each predicted move against the actual move, and in particular the
**reversal-recall**: of the halves where the actual direction flipped vs the prior
half, how many did the model call correctly. This is a pure function over a
backtest ``series`` (sorted by period); it adds no modeling, only measurement.
"""


def _sign(x: float) -> int:
    if x > 0:
        return 1
    if x < 0:
        return -1
    return 0


def directional_metrics(series: list[dict], pred_key: str = "pred") -> dict:
    """Score predicted vs actual direction over a walk-forward series.

    For each point ``t`` with a preceding actual, direction is taken against the
    previous actual: ``actual_dir = sign(actual_t - actual_{t-1})`` and
    ``pred_dir = sign(pred_t - actual_{t-1})``. Flat actual moves (sign 0) are
    skipped (no direction to call). A point is a **reversal** when its actual
    direction differs from the previous non-flat actual direction.

    Returns both rates and the underlying hit/total counts (so results can be
    pooled across tickers by summing counts, not averaging rates).
    """
    pts = [r for r in series if r.get("actual") is not None and r.get(pred_key) is not None]

    n = up_n = down_n = rev_n = cont_n = 0
    hits = up_hits = down_hits = rev_hits = cont_hits = 0
    last_dir: int | None = None

    for i in range(1, len(pts)):
        prev = float(pts[i - 1]["actual"])
        actual = float(pts[i]["actual"])
        pred = float(pts[i][pred_key])
        actual_dir = _sign(actual - prev)
        if actual_dir == 0:
            continue  # no move to call; leave last_dir unchanged
        pred_dir = _sign(pred - prev)
        hit = int(pred_dir == actual_dir)

        n += 1
        hits += hit
        if actual_dir > 0:
            up_n += 1
            up_hits += hit
        else:
            down_n += 1
            down_hits += hit
        if last_dir is not None:
            if actual_dir != last_dir:
                rev_n += 1
                rev_hits += hit
            else:
                cont_n += 1
                cont_hits += hit
        last_dir = actual_dir

    def rate(h: int, d: int) -> float | None:
        return (h / d) if d else None

    up_acc = rate(up_hits, up_n)
    down_acc = rate(down_hits, down_n)
    balanced = (up_acc + down_acc) / 2 if up_acc is not None and down_acc is not None else None

    return {
        "n_scored": n,
        "directional_accuracy": rate(hits, n),
        "up_accuracy": up_acc,
        "down_accuracy": down_acc,
        "balanced_accuracy": balanced,
        "reversal_recall": rate(rev_hits, rev_n),
        "continuation_accuracy": rate(cont_hits, cont_n),
        # raw counts, for pooling across tickers
        "counts": {
            "hits": hits, "n": n,
            "up_hits": up_hits, "up_n": up_n,
            "down_hits": down_hits, "down_n": down_n,
            "reversal_hits": rev_hits, "reversal_n": rev_n,
            "continuation_hits": cont_hits, "continuation_n": cont_n,
        },
    }


def directional_metrics_from_growth(
    series: list[dict], actual_key: str = "g_actual", pred_key: str = "g_pred"
) -> dict:
    """Same scoring as :func:`directional_metrics`, but for a **nowcast** series
    where each row already carries the same-half *growth* (actual and predicted).

    The forecast series infers direction from consecutive actual *levels*, so it
    needs a contiguous series. A nowcast predicts a half's own growth
    ``g_T = (result_T − result_{T-1}) / |result_{T-1}|`` directly, so
    ``sign(g)`` is the within-half direction with no dependence on the previous
    series element — robust to any walk-forward warm-up gaps. Rows must be
    ordered by period; a **reversal** is a point whose actual direction differs
    from the previous scored (non-flat) point's. Returns the same rate+counts
    shape as :func:`directional_metrics`, so :func:`pool_counts` aggregates both.
    """
    pts = [r for r in series
           if r.get(actual_key) is not None and r.get(pred_key) is not None]

    n = up_n = down_n = rev_n = cont_n = 0
    hits = up_hits = down_hits = rev_hits = cont_hits = 0
    last_dir: int | None = None

    for r in pts:
        actual_dir = _sign(float(r[actual_key]))
        if actual_dir == 0:
            continue
        pred_dir = _sign(float(r[pred_key]))
        hit = int(pred_dir == actual_dir)

        n += 1
        hits += hit
        if actual_dir > 0:
            up_n += 1
            up_hits += hit
        else:
            down_n += 1
            down_hits += hit
        if last_dir is not None:
            if actual_dir != last_dir:
                rev_n += 1
                rev_hits += hit
            else:
                cont_n += 1
                cont_hits += hit
        last_dir = actual_dir

    def rate(h: int, d: int) -> float | None:
        return (h / d) if d else None

    up_acc = rate(up_hits, up_n)
    down_acc = rate(down_hits, down_n)
    balanced = (up_acc + down_acc) / 2 if up_acc is not None and down_acc is not None else None
    return {
        "n_scored": n,
        "directional_accuracy": rate(hits, n),
        "up_accuracy": up_acc,
        "down_accuracy": down_acc,
        "balanced_accuracy": balanced,
        "reversal_recall": rate(rev_hits, rev_n),
        "continuation_accuracy": rate(cont_hits, cont_n),
        "counts": {
            "hits": hits, "n": n,
            "up_hits": up_hits, "up_n": up_n,
            "down_hits": down_hits, "down_n": down_n,
            "reversal_hits": rev_hits, "reversal_n": rev_n,
            "continuation_hits": cont_hits, "continuation_n": cont_n,
        },
    }


def pool_counts(metric_dicts: list[dict]) -> dict:
    """Pool per-ticker ``directional_metrics`` into panel-wide rates by summing
    the underlying counts (correct aggregation; not a mean of per-ticker rates)."""
    keys = ["hits", "n", "up_hits", "up_n", "down_hits", "down_n",
            "reversal_hits", "reversal_n", "continuation_hits", "continuation_n"]
    tot = {k: 0 for k in keys}
    for m in metric_dicts:
        c = m.get("counts", {})
        for k in keys:
            tot[k] += c.get(k, 0)

    def rate(h: str, d: str) -> float | None:
        return (tot[h] / tot[d]) if tot[d] else None

    up = rate("up_hits", "up_n")
    down = rate("down_hits", "down_n")
    return {
        "n_scored": tot["n"],
        "directional_accuracy": rate("hits", "n"),
        "up_accuracy": up,
        "down_accuracy": down,
        "balanced_accuracy": (up + down) / 2 if up is not None and down is not None else None,
        "reversal_recall": rate("reversal_hits", "reversal_n"),
        "reversal_n": tot["reversal_n"],
        "continuation_accuracy": rate("continuation_hits", "continuation_n"),
    }


__all__ = ["directional_metrics", "directional_metrics_from_growth", "pool_counts"]
