from __future__ import annotations

"""Explainability context: the macro/micro factors behind a forecast, and the
current-half-year environment summary for the overview side card.

``forecast_factors`` reads the ticker's inference-row feature values (the exact
inputs the model sees for the next period) and groups them into a macro
(environment) set and a micro (company-specific) set with human labels. This is
the "relevant macro + micro economic factors" panel.

``current_half_summary`` powers the overview card: FX trend plus the latest
policy (CBR) decisions and their dates.
"""

import pandas as pd

from abojani_insight.db import get_conn
from abojani_insight.features.half_year import CBR_EVENT_TYPE, INFERENCE_FLAG
from abojani_insight.services.signals import fx_signals

# Curated, interpretable factor sets (not the full ~57 columns). Each entry is
# (feature_column, human_label, unit_hint). Values pulled from the inference row.
_MACRO_FACTORS = [
    ("pol_KE_CBR_level", "CBR policy rate", "%"),
    ("pol_KE_INFLATION_MONTHLY_level", "Inflation (monthly)", "%"),
    ("pol_KE_TBILL_91D_level", "91-day T-bill", "%"),
    ("pol_KE_GDP_REAL_GROWTH_level", "Real GDP growth", "%"),
    ("fx_USDKES_mean", "USD/KES (window avg)", "KES"),
    ("fx_USDKES_ret", "USD/KES return", "ratio"),
    ("gm_us_policy_rate_level", "US Fed Funds rate", "%"),
    ("gm_us_10y_level", "US 10Y yield", "%"),
    ("gm_brent_level", "Brent crude", "USD/bbl"),
    ("gm_usd_index_level", "US Dollar index", "index"),
    ("evt_count", "CBR decisions in window", "count"),
    ("evt_last_delta", "Last CBR move", "pp"),
]
_MICRO_FACTORS = [
    ("net_profit_lag1", "Net profit (prev half)", "KES m"),
    ("profit_before_tax_lag1", "PBT (prev half)", "KES m"),
    ("revenue_lag1", "Revenue (prev half)", "KES m"),
    ("net_profit_chg_lag1", "Net profit change (prev half)", "KES m"),
    ("eq_ret", "Share price return", "ratio"),
    ("eq_vol", "Share price volatility", "ratio"),
    ("idx_NSE20_ret", "NSE20 return", "ratio"),
    ("idx_NASI_ret", "NASI return", "ratio"),
]


def _pick(row: pd.Series, spec: list[tuple[str, str, str]]) -> list[dict]:
    out: list[dict] = []
    for col, label, unit in spec:
        if col not in row.index:
            continue
        val = row[col]
        out.append(
            {
                "key": col,
                "label": label,
                "unit": unit,
                "value": None if pd.isna(val) else float(val),
            }
        )
    return out


def forecast_factors(ticker: str, target: str) -> dict:
    """Macro + micro feature values from the ticker's inference (next-period) row."""
    from abojani_insight.features.half_year import load_feature_matrix

    matrix = load_feature_matrix()
    tkr = ticker.upper()
    inf = matrix[(matrix["ticker"] == tkr) & (matrix[INFERENCE_FLAG])]
    if inf.empty:
        return {"ticker": tkr, "target": target, "macro": [], "micro": [], "period_end": None}
    row = inf.iloc[-1]
    return {
        "ticker": tkr,
        "target": target,
        "period_end": str(row.get("period_end")),
        "macro": _pick(row, _MACRO_FACTORS),
        "micro": _pick(row, _MICRO_FACTORS),
    }


def current_half_summary() -> dict:
    """Environment snapshot for the overview card: FX trend + recent CBR decisions."""
    fx = fx_signals("USDKES", 90).get("data")

    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT event_type, decision_date, value, delta, source_url
            FROM events
            WHERE event_type = ?
            ORDER BY decision_date DESC
            LIMIT 5
            """,
            (CBR_EVENT_TYPE,),
        ).fetchall()

    events = [
        {
            "event_type": r["event_type"],
            "decision_date": r["decision_date"],
            "value": r["value"],
            "delta": r["delta"],
            "source_url": r["source_url"],
        }
        for r in rows
    ]
    return {
        "fx_usdkes": fx,  # {as_of, level, vol_30d, trend, window_days} or None
        "latest_cbr": events[0] if events else None,
        "recent_cbr_decisions": events,
    }
