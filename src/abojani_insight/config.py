from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    db_path: str
    api_key: str | None
    ecb_series_key: str | None
    ecb_sdmx_base: str
    imf_series_key: str | None
    imf_sdmx_base: str
    fred_api_key: str | None
    fred_base: str


def load_settings() -> Settings:
    db_path = os.getenv("ABOJANI_DB_PATH", "./data/abojani.db")
    api_key = os.getenv("ABOJANI_API_KEY")
    ecb_series_key = os.getenv("ABOJANI_ECB_SERIES_KEY")
    ecb_sdmx_base = os.getenv("ABOJANI_ECB_SDMX_BASE", "https://sdw.ecb.europa.eu/service")
    imf_series_key = os.getenv("ABOJANI_IMF_SERIES_KEY")
    imf_sdmx_base = os.getenv(
        "ABOJANI_IMF_SDMX_BASE", "https://dataservices.imf.org/REST/SDMX_JSON.svc"
    )
    fred_api_key = os.getenv("ABOJANI_FRED_API_KEY")
    fred_base = os.getenv("ABOJANI_FRED_BASE", "https://api.stlouisfed.org/fred")
    return Settings(
        db_path=db_path,
        api_key=api_key,
        ecb_series_key=ecb_series_key,
        ecb_sdmx_base=ecb_sdmx_base,
        imf_series_key=imf_series_key,
        imf_sdmx_base=imf_sdmx_base,
        fred_api_key=fred_api_key,
        fred_base=fred_base,
    )
