from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

import pandas as pd

from abojani_insight.db import get_conn


@dataclass(frozen=True)
class FinancialRecord:
    ticker: str
    period_start: str
    period_end: str
    report_date: str | None
    net_profit: float | None
    profit_before_tax: float | None
    revenue: float | None
    eps: float | None


def ingest_financials(records: Iterable[FinancialRecord]) -> int:
    inserted = 0
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        for record in records:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO financials_half_year (
                    ticker,
                    period_start,
                    period_end,
                    report_date,
                    net_profit,
                    profit_before_tax,
                    revenue,
                    eps,
                    ingested_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.ticker,
                    record.period_start,
                    record.period_end,
                    record.report_date,
                    record.net_profit,
                    record.profit_before_tax,
                    record.revenue,
                    record.eps,
                    now,
                ),
            )
            inserted += cur.rowcount
        conn.commit()
    return inserted


def parse_financials_csv(df: pd.DataFrame) -> list[FinancialRecord]:
    required = {"ticker", "period_start", "period_end"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")

    records: list[FinancialRecord] = []
    for _, row in df.iterrows():
        records.append(
            FinancialRecord(
                ticker=str(row["ticker"]).upper(),
                period_start=str(row["period_start"]),
                period_end=str(row["period_end"]),
                report_date=str(row["report_date"]) if "report_date" in df.columns else None,
                net_profit=_safe_float(row, "net_profit"),
                profit_before_tax=_safe_float(row, "profit_before_tax"),
                revenue=_safe_float(row, "revenue"),
                eps=_safe_float(row, "eps"),
            )
        )
    return records


def _safe_float(row: pd.Series, key: str) -> float | None:
    if key not in row:
        return None
    value = row[key]
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
