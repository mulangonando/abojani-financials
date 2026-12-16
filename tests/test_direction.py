from __future__ import annotations

from abojani_insight.services.direction import directional_metrics, pool_counts


class TestDirectionalMetrics:
    def test_all_correct(self) -> None:
        # up, up, down — predictions on the right side of the prior actual each time.
        series = [
            {"actual": 100.0, "pred": 100.0},
            {"actual": 110.0, "pred": 108.0},  # up called up
            {"actual": 130.0, "pred": 125.0},  # up called up (continuation)
            {"actual": 90.0, "pred": 95.0},    # down called down (reversal)
        ]
        m = directional_metrics(series)
        assert m["n_scored"] == 3
        assert m["directional_accuracy"] == 1.0
        assert m["up_accuracy"] == 1.0
        assert m["down_accuracy"] == 1.0
        assert m["reversal_recall"] == 1.0          # the one reversal was called
        assert m["continuation_accuracy"] == 1.0

    def test_momentum_misses_the_turn(self) -> None:
        # Classic momentum failure: model extrapolates up into an actual drop.
        series = [
            {"actual": 100.0, "pred": 100.0},
            {"actual": 120.0, "pred": 118.0},  # up, called up (hit)
            {"actual": 90.0, "pred": 130.0},   # actual DOWN, pred UP (miss) — a reversal
        ]
        m = directional_metrics(series)
        assert m["n_scored"] == 2
        assert m["up_accuracy"] == 1.0          # nailed the continuation up
        assert m["down_accuracy"] == 0.0        # missed the down
        assert m["reversal_recall"] == 0.0      # missed the reversal
        assert m["counts"]["reversal_n"] == 1

    def test_flat_actual_moves_skipped(self) -> None:
        series = [
            {"actual": 100.0, "pred": 100.0},
            {"actual": 100.0, "pred": 105.0},  # flat actual → skipped
            {"actual": 110.0, "pred": 108.0},  # up vs 100 → counted
        ]
        m = directional_metrics(series)
        assert m["n_scored"] == 1
        assert m["directional_accuracy"] == 1.0

    def test_pool_counts_sums_not_averages(self) -> None:
        a = directional_metrics([
            {"actual": 10.0, "pred": 10.0}, {"actual": 12.0, "pred": 11.0},  # up hit
        ])
        b = directional_metrics([
            {"actual": 10.0, "pred": 10.0}, {"actual": 8.0, "pred": 11.0},   # down miss
        ])
        pooled = pool_counts([a, b])
        assert pooled["n_scored"] == 2
        assert pooled["directional_accuracy"] == 0.5
        assert pooled["up_accuracy"] == 1.0
        assert pooled["down_accuracy"] == 0.0

    def test_empty_series(self) -> None:
        m = directional_metrics([])
        assert m["n_scored"] == 0
        assert m["directional_accuracy"] is None
        assert m["reversal_recall"] is None
