from __future__ import annotations

import io
from datetime import datetime

import pandas as pd
import requests

CBK_FOREX_URL = "https://www.centralbank.go.ke/forex/"

CURRENCY_MAP = {
    "US DOLLAR": "USDKES",
    "EURO": "EURKES",
    "STG POUND": "GBPKES",
}


def fetch_cbk_fx_rates() -> list[dict]:
    response = requests.get(CBK_FOREX_URL, timeout=30)
    response.raise_for_status()

    tables = pd.read_html(io.StringIO(response.text))
    fx_table = _find_fx_table(tables)
    if fx_table is None:
        return []

    fx_table.columns = [str(col).strip().lower() for col in fx_table.columns]
    required = {"date", "currency", "exchange rate"}
    if not required.issubset(set(fx_table.columns)):
        return []

    records: list[dict] = []
    for _, row in fx_table.iterrows():
        currency = str(row.get("currency", "")).strip().upper()
        if currency not in CURRENCY_MAP:
            continue
        date_str = str(row.get("date", "")).strip()
        rate_str = str(row.get("exchange rate", "")).strip()
        if not date_str or not rate_str:
            continue
        try:
            rate = float(rate_str.replace(",", ""))
        except ValueError:
            continue
        iso_date = _parse_cbk_date(date_str)
        if not iso_date:
            continue
        records.append(
            {
                "pair": CURRENCY_MAP[currency],
                "date": iso_date,
                "rate": rate,
                "source": "cbk",
            }
        )
    return records


def _find_fx_table(tables: list[pd.DataFrame]) -> pd.DataFrame | None:
    for table in tables:
        columns = [str(col).strip().lower() for col in table.columns]
        if {"date", "currency", "exchange rate"}.issubset(set(columns)):
            return table
    return None


def _parse_cbk_date(date_str: str) -> str | None:
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(date_str, fmt).date().isoformat()
        except ValueError:
            continue
    return None
