from __future__ import annotations

import pandas as pd
import pytest

from abojani_insight.ingest.equities import parse_equities_csv
from abojani_insight.ingest.financials import parse_financials_csv
from abojani_insight.ingest.fx import parse_fx_csv
from abojani_insight.ingest.indices import parse_indices_df
from abojani_insight.utils_csv import normalize_columns


def test_parse_fx_csv_ok() -> None:
    df = pd.read_csv("data/samples/fx_rates_sample.csv")
    df = normalize_columns(df)
    rates = parse_fx_csv(df, source="manual")
    assert len(rates) == 3
    assert rates[0].pair == "USDKES"


def test_parse_fx_csv_missing_columns() -> None:
    df = pd.DataFrame({"pair": ["USDKES"], "rate": [160.25]})
    df = normalize_columns(df)
    with pytest.raises(ValueError):
        parse_fx_csv(df, source="manual")


def test_parse_financials_csv_ok() -> None:
    df = pd.read_csv("data/samples/financials_half_year_sample.csv")
    df = normalize_columns(df)
    records = parse_financials_csv(df)
    assert len(records) == 3
    assert records[0].ticker == "SCOM"


def test_parse_financials_csv_missing_columns() -> None:
    df = pd.DataFrame({"ticker": ["SCOM"], "period_end": ["2025-06-30"]})
    df = normalize_columns(df)
    with pytest.raises(ValueError):
        parse_financials_csv(df)


def test_parse_equities_csv_ok() -> None:
    df = pd.read_csv("data/samples/equities_prices_sample.csv")
    df = normalize_columns(df)
    records = parse_equities_csv(df, source="manual")
    assert len(records) == 3
    assert records[0].ticker == "SCOM"


def test_parse_equities_csv_missing_columns() -> None:
    df = pd.DataFrame({"ticker": ["SCOM"], "close": [15.2]})
    df = normalize_columns(df)
    with pytest.raises(ValueError):
        parse_equities_csv(df, source="manual")


def test_parse_equities_csv_captures_adj_vwap() -> None:
    df = pd.DataFrame(
        {"ticker": ["SCOM"], "date": ["2025-06-30"], "close": [15.2], "adj_vwap": [15.2]}
    )
    df = normalize_columns(df)
    records = parse_equities_csv(df, source="nse_adj_vwap")
    assert records[0].adj_vwap == 15.2
    assert records[0].close == 15.2


def test_parse_equities_csv_adj_vwap_optional() -> None:
    df = pd.DataFrame({"ticker": ["SCOM"], "date": ["2025-06-30"], "close": [15.2]})
    df = normalize_columns(df)
    records = parse_equities_csv(df, source="manual")
    assert records[0].adj_vwap is None


def test_parse_indices_df_ok() -> None:
    df = pd.DataFrame(
        {"index_code": ["nse20"], "date": ["2025-06-30"], "value": [1800.5]}
    )
    df = normalize_columns(df)
    records = parse_indices_df(df, source="nse")
    assert len(records) == 1
    assert records[0].index_code == "NSE20"
    assert records[0].value == 1800.5


def test_parse_indices_df_missing_columns() -> None:
    df = pd.DataFrame({"index_code": ["NSE20"], "date": ["2025-06-30"]})
    df = normalize_columns(df)
    with pytest.raises(ValueError):
        parse_indices_df(df, source="nse")
