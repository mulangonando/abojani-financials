from __future__ import annotations

from abojani_insight.connectors.cbk_fx import fetch_cbk_fx_rates
from abojani_insight.ingest.fx import FxRate, ingest_fx_rates


def main() -> None:
    records = fetch_cbk_fx_rates()
    rates = [FxRate(**record) for record in records]
    inserted = ingest_fx_rates(rates)
    print(f"Inserted {inserted} CBK FX rows")


if __name__ == "__main__":
    main()
