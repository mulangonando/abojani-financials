from __future__ import annotations

import os

from abojani_insight.connectors.policy_rates import fetch_ecb_series, fetch_imf_series
from abojani_insight.ingest.policy_rates import PolicyRateRecord, ingest_policy_rates


def main() -> None:
    records: list[PolicyRateRecord] = []

    ecb_series = os.getenv("ABOJANI_ECB_SERIES_KEY")
    ecb_base = os.getenv("ABOJANI_ECB_SDMX_BASE", "https://sdw.ecb.europa.eu/service")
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

    imf_series = os.getenv("ABOJANI_IMF_SERIES_KEY")
    imf_base = os.getenv("ABOJANI_IMF_SDMX_BASE", "https://dataservices.imf.org/REST/SDMX_JSON.svc")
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
    print(f"Inserted {inserted} policy rate rows")


if __name__ == "__main__":
    main()
