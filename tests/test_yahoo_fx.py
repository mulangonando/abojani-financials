from __future__ import annotations

"""Yahoo FX fallback connector tests (Phase 5). No network — a mocked chart payload."""

from datetime import datetime, timezone

from abojani_insight.connectors import yahoo_fx


def _epoch(day: str) -> int:
    return int(datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())


def _chart(closes: list[float | None], start="2026-07-01") -> dict:
    stamps = [_epoch("2026-07-0%d" % (i + 1)) for i in range(len(closes))]
    return {"chart": {"error": None, "result": [
        {"timestamp": stamps,
         "indicators": {"quote": [{"close": closes}]}}]}}


def test_calibration_applied() -> None:
    rows = yahoo_fx._parse_chart(_chart([100.0]), "USDKES", yahoo_fx.YAHOO_CALIBRATION["USDKES"])
    assert len(rows) == 1
    # 100 × 1.00668 = 100.668, so the Yahoo close is lifted to the CBK-equivalent level.
    assert rows[0]["rate"] == 100.668
    assert rows[0]["pair"] == "USDKES"
    assert rows[0]["source"] == "yahoo"
    assert rows[0]["date"] == "2026-07-01"


def test_raw_when_no_calibration() -> None:
    rows = yahoo_fx._parse_chart(_chart([100.0]), "USDKES", 1.0)
    assert rows[0]["rate"] == 100.0


def test_nulls_skipped() -> None:
    rows = yahoo_fx._parse_chart(_chart([130.0, None, 131.0]), "USDKES", 1.0)
    assert [r["rate"] for r in rows] == [130.0, 131.0]


def test_chart_error_raises() -> None:
    import pytest
    with pytest.raises(RuntimeError):
        yahoo_fx._parse_chart({"chart": {"error": "Not Found", "result": None}}, "USDKES", 1.0)


def test_empty_result_returns_nothing() -> None:
    assert yahoo_fx._parse_chart({"chart": {"result": []}}, "USDKES", 1.0) == []


def test_jpy_not_in_calibration_table() -> None:
    # Yahoo has no JPYKES=X; it must not be a default pair, so it stays stale when CBK is down.
    assert "JPYKES" not in yahoo_fx.YAHOO_CALIBRATION
    assert set(yahoo_fx.YAHOO_CALIBRATION) == {"USDKES", "EURKES", "GBPKES"}


def test_fetch_uses_injected_session() -> None:
    """fetch_yahoo_fx_rates reads from the session without real network."""
    class FakeResp:
        def __init__(self, payload): self._p = payload; self.status_code = 200
        def raise_for_status(self): pass
        def json(self): return self._p

    class FakeSession:
        def __init__(self): self.calls = []
        def get(self, url, **kw):
            self.calls.append(url)
            return FakeResp(_chart([128.0]))

    sess = FakeSession()
    rows = yahoo_fx.fetch_yahoo_fx_rates(pairs=["USDKES"], session=sess)
    assert len(rows) == 1
    assert rows[0]["rate"] == round(128.0 * yahoo_fx.YAHOO_CALIBRATION["USDKES"], 4)
    assert len(sess.calls) == 1
