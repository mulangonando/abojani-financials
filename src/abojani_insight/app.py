from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from abojani_insight.config import load_settings
from abojani_insight.db import init_db
from abojani_insight.ingest.events import EventRecord, ingest_events
from abojani_insight.ingest.equities import ingest_equities, parse_equities_csv
from abojani_insight.ingest.financials import ingest_financials, parse_financials_csv
from abojani_insight.ingest.fx import FxRate, ingest_fx_rates, parse_fx_csv
from abojani_insight.ingest.policy_rates import PolicyRateRecord, ingest_policy_rates
from abojani_insight.connectors.cbk_fx import fetch_cbk_fx_rates
from abojani_insight.connectors.announcements import fetch_announcement_text
from abojani_insight.connectors.policy_rates import fetch_ecb_series, fetch_imf_series
from abojani_insight.connectors.fred import FRED_SERIES, fetch_fred_series
from abojani_insight.ingest.announcements import (
    parse_announcements_csv,
    parse_announcements_json,
)
from abojani_insight.services.backtest import backtest_financials, backtest_series
from abojani_insight.services.forecast import (
    financials_forecast,
    forecast_metadata,
    fx_forecast,
)
from abojani_insight.services.catalog import (
    available_methods,
    forecastable_tickers,
    modelable_targets_by_ticker,
    supported_targets,
)
from abojani_insight.services.context import current_half_summary, forecast_factors
from abojani_insight.services.history import pnl_history
from abojani_insight.services import serving_cache
from abojani_insight.services.equities import equities_signals
from abojani_insight.services.signals import fx_signals, fx_summary, latest_event_summary
from abojani_insight.utils_csv import normalize_columns, read_csv_upload

# Built SPA (ui/dist) lives at the repo root, two levels up from this file.
_UI_DIST = Path(__file__).resolve().parents[2] / "ui" / "dist"


def create_app() -> Flask:
    load_dotenv()
    init_db()
    app = Flask(__name__)
    # Allow the SPA dev server (Vite) to call the API cross-origin, incl. the
    # X-API-Key header. Origins are configurable via ABOJANI_CORS_ORIGINS
    # (comma-separated); defaults cover local Vite dev.
    import os

    origins = os.getenv("ABOJANI_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    CORS(app, resources={r"/*": {"origins": [o.strip() for o in origins.split(",") if o.strip()]}},
         allow_headers=["Content-Type", "X-API-Key"])

    @app.before_request
    def check_api_key() -> None:
        # Let CORS preflight through, and never gate the SPA shell/static assets
        # or the health probe — only the JSON API is key-protected. (Routing runs
        # before before_request in Flask, so request.endpoint is already set.)
        if request.method == "OPTIONS":
            return None
        if request.endpoint in ("spa", "static", "health"):
            return None
        settings = load_settings()
        if not settings.api_key:
            return None
        provided = request.headers.get("X-API-Key")
        if provided != settings.api_key:
            return jsonify({"error": "Unauthorized"}), 401
        return None

    @app.get("/health")
    def health() -> Any:
        return jsonify(
            {
                "status": "ok",
                "as_of": datetime.now(timezone.utc).isoformat(),
            }
        )

    @app.get("/nowcast/live")
    def nowcast_live() -> Any:
        """Serve the latest precomputed live nowcast belief (Phase 5, Path B).

        Read-only: the belief is computed by the scheduled recompute
        (`scripts/build_nowcast_cache.py`) and handed over via the shared store
        (Postgres when DATABASE_URL is set, else the local JSON). The web tier only
        reads — no model fitting, no torch. 503 until the first recompute lands.
        """
        from abojani_insight.services.beliefs_store import load_beliefs

        payload = load_beliefs()
        if not payload:
            return jsonify({"error": "no live nowcast available yet; run the recompute"}), 503
        return jsonify(payload)

    @app.post("/ingest/fx")
    def ingest_fx() -> Any:
        if "file" not in request.files:
            return jsonify({"error": "CSV file is required"}), 400
        file = request.files["file"]
        df = read_csv_upload(file.read())
        df = normalize_columns(df)
        source = request.form.get("source")
        rates = parse_fx_csv(df, source)
        inserted = ingest_fx_rates(rates)
        return jsonify({"inserted": inserted})

    @app.post("/ingest/fx/remote")
    def ingest_fx_remote() -> Any:
        records = fetch_cbk_fx_rates()
        if not records:
            return jsonify({"inserted": 0, "warning": "No FX records found"})
        rates = [FxRate(**record) for record in records]
        inserted = ingest_fx_rates(rates)
        return jsonify({"inserted": inserted, "source": "cbk"})

    @app.post("/ingest/events")
    def ingest_events_endpoint() -> Any:
        payload = request.get_json(silent=True)
        if payload is None:
            return jsonify({"error": "JSON body required"}), 400
        events = []
        for item in payload if isinstance(payload, list) else [payload]:
            events.append(
                EventRecord(
                    event_type=str(item.get("event_type")),
                    decision_date=str(item.get("decision_date")),
                    effective_date=item.get("effective_date"),
                    value=_safe_float(item.get("value")),
                    delta=_safe_float(item.get("delta")),
                    tone=item.get("tone"),
                    source_url=item.get("source_url"),
                    raw_text=item.get("raw_text"),
                )
            )
        inserted = ingest_events(events)
        return jsonify({"inserted": inserted})

    @app.post("/ingest/announcements")
    def ingest_announcements_endpoint() -> Any:
        payload = request.get_json(silent=True)
        if payload is None:
            return jsonify({"error": "JSON body required"}), 400
        events = parse_announcements_json(payload)
        inserted = ingest_events(events)
        return jsonify({"inserted": inserted})

    @app.post("/ingest/announcements/csv")
    def ingest_announcements_csv_endpoint() -> Any:
        if "file" not in request.files:
            return jsonify({"error": "CSV file is required"}), 400
        file = request.files["file"]
        df = read_csv_upload(file.read())
        df = normalize_columns(df)
        events = parse_announcements_csv(df)
        inserted = ingest_events(events)
        return jsonify({"inserted": inserted})

    @app.post("/ingest/announcements/remote")
    def ingest_announcements_remote() -> Any:
        payload = request.get_json(silent=True)
        if payload is None:
            return jsonify({"error": "JSON body required"}), 400
        urls = payload.get("urls") if isinstance(payload, dict) else None
        if not urls:
            url = payload.get("url") if isinstance(payload, dict) else None
            urls = [url] if url else []
        events: list[EventRecord] = []
        for url in urls:
            if not url:
                continue
            raw_text = fetch_announcement_text(url)
            events.extend(parse_announcements_json({"raw_text": raw_text, "source_url": url}))
        inserted = ingest_events(events)
        return jsonify({"inserted": inserted, "count": len(events)})

    @app.post("/ingest/financials/half-year")
    def ingest_financials_endpoint() -> Any:
        if "file" not in request.files:
            return jsonify({"error": "CSV file is required"}), 400
        file = request.files["file"]
        df = read_csv_upload(file.read())
        df = normalize_columns(df)
        records = parse_financials_csv(df)
        inserted = ingest_financials(records)
        return jsonify({"inserted": inserted})

    @app.post("/ingest/policy-rates/remote")
    def ingest_policy_rates_remote() -> Any:
        records: list[PolicyRateRecord] = []

        settings = load_settings()
        ecb_series = settings.ecb_series_key
        ecb_base = settings.ecb_sdmx_base
        if ecb_series:
            series = fetch_ecb_series(ecb_series, ecb_base)
            for date, value in series.data:
                records.append(
                    PolicyRateRecord(
                        source=series.source,
                        series=series.series,
                        date=date,
                        value=value,
                        unit=series.unit,
                    )
                )

        imf_series = settings.imf_series_key
        imf_base = settings.imf_sdmx_base
        if imf_series:
            series = fetch_imf_series(imf_series, imf_base)
            for date, value in series.data:
                records.append(
                    PolicyRateRecord(
                        source=series.source,
                        series=series.series,
                        date=date,
                        value=value,
                        unit=series.unit,
                    )
                )

        inserted = ingest_policy_rates(records)
        return jsonify({"inserted": inserted})

    @app.post("/ingest/policy-rates/fred")
    def ingest_policy_rates_fred() -> Any:
        settings = load_settings()
        if not settings.fred_api_key:
            return jsonify({"error": "FRED API key not configured"}), 400
        records: list[PolicyRateRecord] = []
        for fred_id in FRED_SERIES:
            series = fetch_fred_series(fred_id, settings.fred_api_key, settings.fred_base)
            for date, value in series.data:
                records.append(
                    PolicyRateRecord(
                        source="fred",
                        series=series.series,
                        date=date,
                        value=value,
                        unit=series.unit,
                    )
                )
        inserted = ingest_policy_rates(records)
        return jsonify({"inserted": inserted, "source": "fred"})

    @app.post("/ingest/equities")
    def ingest_equities_endpoint() -> Any:
        if "file" not in request.files:
            return jsonify({"error": "CSV file is required"}), 400
        file = request.files["file"]
        df = read_csv_upload(file.read())
        df = normalize_columns(df)
        source = request.form.get("source")
        prices = parse_equities_csv(df, source)
        inserted = ingest_equities(prices)
        return jsonify({"inserted": inserted})

    @app.get("/signals")
    def signals() -> Any:
        scope = request.args.get("scope", "fx")
        if scope == "fx":
            pair = request.args.get("pair", "USDKES")
            window = int(request.args.get("window", "90").replace("d", ""))
            return jsonify(
                {"as_of": datetime.now(timezone.utc).isoformat(), "fx": fx_signals(pair, window)}
            )
        if scope == "equities":
            ticker = request.args.get("ticker")
            if not ticker:
                return jsonify({"error": "ticker is required"}), 400
            window = int(request.args.get("window", "90").replace("d", ""))
            return jsonify(
                {
                    "as_of": datetime.now(timezone.utc).isoformat(),
                    "equities": equities_signals(ticker, window),
                }
            )
        return jsonify({"error": "scope must be fx or equities"}), 400

    @app.get("/fx")
    def fx() -> Any:
        pair = request.args.get("pair", "USDKES")
        window = int(request.args.get("window", "30").replace("d", ""))
        return jsonify({"as_of": datetime.now(timezone.utc).isoformat(), "fx": fx_signals(pair, window)})

    @app.get("/latest")
    def latest() -> Any:
        pair = request.args.get("pair", "USDKES")
        return jsonify(
            {
                "as_of": datetime.now(timezone.utc).isoformat(),
                "fx": fx_summary(pair),
                "events": latest_event_summary(),
            }
        )

    @app.get("/forecast")
    def forecast() -> Any:
        scope = request.args.get("scope")
        if scope == "fx":
            pair = request.args.get("pair", "USDKES")
            horizon = request.args.get("horizon", "30d")
            horizon_days = int(horizon.replace("d", ""))
            result = fx_forecast(pair, horizon_days)
            return jsonify(
                {
                    **forecast_metadata(),
                    "scope": "fx",
                    "forecast": {
                        result.pair: {
                            "horizon": result.horizon,
                            "expected_range": list(result.expected_range),
                            "direction_prob": result.direction_prob,
                            "method": result.method,
                        }
                    },
                }
            )
        if scope == "financials":
            ticker = request.args.get("ticker")
            target = request.args.get("target", "net_profit")
            method = request.args.get("method", "auto")
            if not ticker:
                return jsonify({"error": "ticker is required"}), 400
            # Serve a precomputed method from the compare cache when available, so
            # the torch-free deploy can return tabpfn/lightgbm/srmr/varx (which it
            # can't fit live). Falls through to a live fit for "auto" / cache miss.
            cached = serving_cache.get(serving_cache.compare_key(ticker, target))
            if cached is not None:
                entry = cached.get("methods", {}).get(method)
                if isinstance(entry, dict) and "error" not in entry:
                    return jsonify(
                        {
                            **forecast_metadata(),
                            "scope": "financials",
                            "forecast": {ticker.upper(): entry},
                        }
                    )
            result = financials_forecast(ticker, target, method=method)
            return jsonify(
                {
                    **forecast_metadata(),
                    "scope": "financials",
                    "forecast": {result.ticker: _financials_forecast_dict(result)},
                }
            )
        return jsonify({"error": "scope must be fx or financials"}), 400

    @app.get("/forecast/compare")
    def forecast_compare() -> Any:
        """Every method's forecast for one ticker/target, side by side."""
        ticker = request.args.get("ticker")
        target = request.args.get("target", "net_profit")
        if not ticker:
            return jsonify({"error": "ticker is required"}), 400
        cached = serving_cache.get(serving_cache.compare_key(ticker, target))
        if cached is not None:
            return jsonify(cached)
        # Only the methods actually installed in this environment (so a slim
        # deploy without statsmodels/lightgbm/tabpfn doesn't attempt them).
        methods = available_methods()
        out: dict[str, Any] = {}
        for m in methods:
            try:
                out[m] = _financials_forecast_dict(financials_forecast(ticker, target, method=m))
            except Exception as exc:  # keep the rest of the table usable
                out[m] = {"error": f"{type(exc).__name__}: {exc}"}
        return jsonify(
            {**forecast_metadata(), "ticker": ticker.upper(), "target": target, "methods": out}
        )

    @app.get("/history")
    def history() -> Any:
        ticker = request.args.get("ticker")
        target = request.args.get("target", "net_profit")
        if not ticker:
            return jsonify({"error": "ticker is required"}), 400
        return jsonify(
            {
                **forecast_metadata(),
                "ticker": ticker.upper(),
                "target": target,
                "history": pnl_history(ticker, target),
            }
        )

    @app.get("/context")
    def context() -> Any:
        ticker = request.args.get("ticker")
        target = request.args.get("target", "net_profit")
        if not ticker:
            return jsonify({"error": "ticker is required"}), 400
        return jsonify({**forecast_metadata(), **forecast_factors(ticker, target)})

    @app.get("/context/current-half")
    def context_current_half() -> Any:
        return jsonify({**forecast_metadata(), **current_half_summary()})

    @app.get("/meta/catalog")
    def meta_catalog() -> Any:
        # Methods usable in this environment, plus any the shipped serving cache
        # can serve (so the torch-free deploy still offers tabpfn/lightgbm/etc.).
        methods = available_methods()
        methods = methods + [m for m in serving_cache.cache_methods() if m not in methods]
        return jsonify(
            {
                **forecast_metadata(),
                "tickers": forecastable_tickers(),
                "targets": supported_targets(),
                "methods": methods,
                "ticker_targets": modelable_targets_by_ticker(),
            }
        )

    @app.get("/backtest")
    def backtest() -> Any:
        scope = request.args.get("scope")
        if scope != "financials":
            return jsonify({"error": "Only financials backtest is available in MVP"}), 400
        ticker = request.args.get("ticker")
        target = request.args.get("target", "net_profit")
        method = request.args.get("method", "drift")
        if not ticker:
            return jsonify({"error": "ticker is required"}), 400
        result = backtest_financials(ticker, target, method=method)
        return jsonify(result)

    @app.get("/backtest/series")
    def backtest_series_route() -> Any:
        ticker = request.args.get("ticker")
        target = request.args.get("target", "net_profit")
        method = request.args.get("method", "drift")
        if not ticker:
            return jsonify({"error": "ticker is required"}), 400
        cached = serving_cache.get(serving_cache.backtest_key(ticker, target, method))
        if cached is not None:
            return jsonify(cached)
        return jsonify(backtest_series(ticker, target, method=method))

    # --- SPA (served in the combined deployment) ------------------------------
    # Registered last so every exact API rule above out-ranks this catch-all.
    # Serves a real file from ui/dist when one exists, else index.html so the
    # client-side router can handle the path. Exempt from the API-key gate.
    @app.route("/", defaults={"path": ""})
    @app.route("/<path:path>")
    def spa(path: str) -> Any:
        if path and (_UI_DIST / path).is_file():
            return send_from_directory(_UI_DIST, path)
        if (_UI_DIST / "index.html").is_file():
            return send_from_directory(_UI_DIST, "index.html")
        return (
            jsonify(
                {
                    "error": "UI not built",
                    "hint": "cd ui && npm install && npm run build",
                }
            ),
            404,
        )

    return app


def _financials_forecast_dict(result: Any) -> dict:
    """Serialize a FinancialsForecast, including the explainability drivers."""
    return {
        "horizon": result.horizon,
        "target": result.target,
        "point_estimate": result.point_estimate,
        "expected_range": (
            list(result.expected_range) if result.expected_range else None
        ),
        "method": result.method,
        "drivers": [
            {"feature": name, "value": value, "label": _humanize_feature(name)}
            for name, value in (result.drivers or ())
        ],
    }


def _humanize_feature(name: str) -> str:
    """Turn a raw feature column into a readable label for the drivers panel."""
    mapping = {
        "pol_KE_CBR_level": "CBR policy rate",
        "pol_KE_CBR_chg": "CBR rate change",
        "pol_KE_INFLATION_MONTHLY_level": "Inflation (monthly)",
        "pol_KE_TBILL_91D_level": "91-day T-bill",
        "pol_KE_GDP_REAL_GROWTH_level": "Real GDP growth",
        "gm_us_policy_rate_level": "US Fed Funds rate",
        "gm_us_policy_rate_chg": "US Fed Funds change",
        "gm_us_10y_level": "US 10Y yield",
        "gm_us_10y_chg": "US 10Y yield change",
        "gm_brent_level": "Brent crude",
        "gm_usd_index_level": "US Dollar index",
        "fx_USDKES_mean": "USD/KES (avg)",
        "fx_USDKES_ret": "USD/KES return",
        "fx_USDKES_vol": "USD/KES volatility",
        "evt_count": "CBR decisions in window",
        "evt_last_delta": "Last CBR move",
        "evt_days_since": "Days since last CBR decision",
        "eq_ret": "Share price return",
        "eq_vol": "Share price volatility",
        "idx_NSE20_vol": "NSE20 volatility",
        "idx_NSE20_ret": "NSE20 return",
    }
    if name in mapping:
        return mapping[name]
    # Lagged fundamentals: net_profit_lag1 -> "Net profit (lag 1)" etc.
    for base in ("net_profit", "profit_before_tax", "revenue"):
        if name.startswith(base):
            rest = name[len(base):].lstrip("_")
            pretty = base.replace("_", " ").capitalize()
            return f"{pretty} ({rest})" if rest else pretty
    return name.replace("_", " ")


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
