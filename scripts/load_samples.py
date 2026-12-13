from __future__ import annotations

from pathlib import Path

import pandas as pd

from abojani_insight.db import init_db
from abojani_insight.ingest.equities import ingest_equities, parse_equities_csv
from abojani_insight.ingest.financials import ingest_financials, parse_financials_csv
from abojani_insight.ingest.fx import ingest_fx_rates, parse_fx_csv
from abojani_insight.utils_csv import normalize_columns


def _load_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    return normalize_columns(df)


def main() -> None:
    init_db()
    base = Path("data/samples")

    fx_df = _load_csv(base / "fx_rates_sample.csv")
    fx_rates = parse_fx_csv(fx_df, source="manual")
    fx_inserted = ingest_fx_rates(fx_rates)

    equities_df = _load_csv(base / "equities_prices_sample.csv")
    equities = parse_equities_csv(equities_df, source="manual")
    equities_inserted = ingest_equities(equities)

    financials_df = _load_csv(base / "financials_half_year_sample.csv")
    financials = parse_financials_csv(financials_df)
    financials_inserted = ingest_financials(financials)

    print("Loaded sample data:")
    print(f"  FX rows: {fx_inserted}")
    print(f"  Equities rows: {equities_inserted}")
    print(f"  Financials rows: {financials_inserted}")


if __name__ == "__main__":
    main()
