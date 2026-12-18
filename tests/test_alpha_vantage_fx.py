from __future__ import annotations

"""Alpha Vantage FX connector tests (Phase 5). No network — mocked FX_DAILY payloads."""

import pytest

from abojani_insight.connectors import alpha_vantage_fx as av


def _fx_daily(rows: dict[str, str]) -> dict:
    return {"Meta Data": {"5. Last Refreshed": "2026-07-13"},
            "Time Series FX (Daily)": {d: {"4. close": c} for d, c in rows.items()}}


def test_parse_basic_raw() -> None:
    rows = av._parse_fx_daily(_fx_daily({"2026-07-13": "129.45", "2026-07-12": "129.50"}),
                              "USDKES", 1.0)
    assert len(rows) == 2
    assert {r["date"] for r in rows} == {"2026-07-13", "2026-07-12"}
    assert rows[0]["source"] == "alphavantage"
    assert rows[0]["pair"] == "USDKES"
    assert any(r["rate"] == 129.45 for r in rows)


def test_calibration_applied() -> None:
    rows = av._parse_fx_daily(_fx_daily({"2026-07-13": "100.0"}), "USDKES", 1.0067)
    assert rows[0]["rate"] == 100.67


def test_rate_limit_note_raises() -> None:
    with pytest.raises(RuntimeError, match="Alpha Vantage"):
        av._parse_fx_daily({"Note": "thank you ... 25 requests per day"}, "USDKES", 1.0)


def test_error_message_raises() -> None:
    with pytest.raises(RuntimeError):
        av._parse_fx_daily({"Error Message": "Invalid API call"}, "USDKES", 1.0)


def test_missing_key_raises(monkeypatch) -> None:
    monkeypatch.delenv("ABOJANI_ALPHAVANTAGE_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="not set"):
        av.fetch_av_fx_rates(["USDKES"])


def test_calibration_set_from_validation() -> None:
    # Validated (level) against CBK: tiny ~0.16% factors for the three majors.
    assert set(av.AV_CALIBRATION) == {"USDKES", "EURKES", "GBPKES"}
    assert all(1.0 < f < 1.02 for f in av.AV_CALIBRATION.values())


def test_fetch_uses_injected_session() -> None:
    class FakeResp:
        def __init__(self, p): self._p = p; self.status_code = 200
        def raise_for_status(self): pass
        def json(self): return self._p

    class FakeSession:
        def __init__(self): self.calls = []
        def get(self, url, **kw):
            self.calls.append(kw.get("params", {}))
            return FakeResp(_fx_daily({"2026-07-13": "128.0"}))

    sess = FakeSession()
    rows = av.fetch_av_fx_rates(["USDKES"], api_key="DUMMY", session=sess)
    assert len(rows) == 1
    assert rows[0]["rate"] == round(128.0 * av.AV_CALIBRATION["USDKES"], 4)
    assert sess.calls[0]["from_symbol"] == "USD" and sess.calls[0]["to_symbol"] == "KES"
    assert sess.calls[0]["apikey"] == "DUMMY"
