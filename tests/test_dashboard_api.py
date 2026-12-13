from __future__ import annotations

"""Dashboard API + helper tests (Flask test client over the loaded DB).

These exercise the additive endpoints the SPA depends on. They read the real
``financials_half_year`` data, so they skip cleanly when the DB is empty
(e.g. a fresh checkout before the historical load).
"""

import pytest
from dotenv import load_dotenv

from abojani_insight.app import create_app
from abojani_insight.config import load_settings
from abojani_insight.services.backtest import backtest_series
from abojani_insight.services.catalog import forecastable_tickers


@pytest.fixture(scope="module")
def client():
    load_dotenv()
    return create_app().test_client()


@pytest.fixture(scope="module")
def auth():
    load_dotenv()
    key = load_settings().api_key
    return {"X-API-Key": key} if key else {}


def _a_ticker() -> str:
    tickers = forecastable_tickers()
    if not tickers:
        pytest.skip("no financials data loaded")
    names = {t["ticker"] for t in tickers}
    return "KCB" if "KCB" in names else sorted(names)[0]


def test_meta_catalog(client, auth) -> None:
    body = client.get("/meta/catalog", headers=auth).get_json()
    assert set(body["targets"]) == {"net_profit", "profit_before_tax"}
    assert "drift" in body["methods"] and "ridge" in body["methods"]
    assert all({"ticker", "name", "sector"} <= set(t) for t in body["tickers"])


def test_forecast_includes_drivers(client, auth) -> None:
    tkr = _a_ticker()
    r = client.get(f"/forecast?scope=financials&ticker={tkr}&target=net_profit&method=ridge",
                   headers=auth)
    assert r.status_code == 200
    fc = r.get_json()["forecast"][tkr]
    assert "drivers" in fc
    # ridge anchored → signed coefficient drivers with humanized labels.
    if fc["method"].startswith("ridge"):
        assert fc["drivers"]
        assert {"feature", "value", "label"} <= set(fc["drivers"][0])


def test_forecast_compare_has_all_methods(client, auth) -> None:
    tkr = _a_ticker()
    body = client.get(f"/forecast/compare?ticker={tkr}&target=net_profit", headers=auth).get_json()
    assert {"drift", "ridge", "lightgbm", "tabpfn", "ols", "srmr", "varx"} <= set(body["methods"])


def test_backtest_series_length_matches_n(client, auth) -> None:
    tkr = _a_ticker()
    body = client.get(f"/backtest/series?ticker={tkr}&target=net_profit&method=drift",
                      headers=auth).get_json()
    assert len(body["series"]) == body["n"]
    if body["series"]:
        assert {"period_end", "actual", "pred", "base_pred", "lower", "upper"} <= set(body["series"][0])
        # series is ordered by predicted period
        pes = [row["period_end"] for row in body["series"]]
        assert pes == sorted(pes)


def test_backtest_series_direct_helper() -> None:
    tkr = _a_ticker()
    result = backtest_series(tkr, "net_profit", method="ridge")
    assert "series" in result and isinstance(result["series"], list)
    assert len(result["series"]) == result["n"]


def test_history_ordered(client, auth) -> None:
    tkr = _a_ticker()
    hist = client.get(f"/history?ticker={tkr}&target=net_profit", headers=auth).get_json()["history"]
    assert hist
    pes = [h["period_end"] for h in hist]
    assert pes == sorted(pes)
    assert all(isinstance(h["value"], float) for h in hist)


def test_context_macro_micro(client, auth) -> None:
    tkr = _a_ticker()
    body = client.get(f"/context?ticker={tkr}&target=net_profit", headers=auth).get_json()
    assert body["macro"] and body["micro"]
    assert {"key", "label", "unit", "value"} <= set(body["macro"][0])


def test_current_half_summary(client, auth) -> None:
    body = client.get("/context/current-half", headers=auth).get_json()
    assert "fx_usdkes" in body and "latest_cbr" in body and "recent_cbr_decisions" in body
