from __future__ import annotations

"""Historical P&L accessor for charting — the actuals series behind a forecast."""

import pandas as pd

from abojani_insight.db import get_conn
from abojani_insight.services.models import SUPPORTED_TARGETS
from abojani_insight.services.periods import half_year_label


def pnl_history(ticker: str, target: str) -> list[dict]:
    """Ordered half-year actuals for one ticker/target (oldest first).

    Returns ``[{period_end, label, value}]`` for every period with a non-null
    value, so a chart can draw the history line the forecast point extends.
    """
    if target not in SUPPORTED_TARGETS:
        raise ValueError(f"Unsupported target {target!r}; use one of {SUPPORTED_TARGETS}")

    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT period_end, {target} AS value FROM financials_half_year "
            f"WHERE ticker = ? AND {target} IS NOT NULL ORDER BY period_end ASC",
            (ticker.upper(),),
        ).fetchall()

    out: list[dict] = []
    for row in rows:
        val = pd.to_numeric(row["value"], errors="coerce")
        if pd.isna(val):
            continue
        period_end = str(row["period_end"])
        out.append(
            {
                "period_end": period_end,
                "label": half_year_label(ticker, period_end),
                "value": float(val),
            }
        )
    return out
