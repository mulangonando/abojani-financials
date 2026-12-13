from __future__ import annotations

from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest

from abojani_insight.cleaning import coerce_float, coerce_iso_date


class TestCoerceIsoDate:
    def test_excel_serial_anchor(self) -> None:
        # 42654 is 2016-10-11 under the 1899-12-30 epoch (2016-01-01 == serial 42370).
        assert coerce_iso_date(42654, "excel_serial") == "2016-10-11"
        assert coerce_iso_date(42654.0, "excel_serial") == "2016-10-11"

    def test_ddmmyyyy_is_day_first(self) -> None:
        # Day <= 12 would silently swap under a month-first parser.
        assert coerce_iso_date("03/04/2016", "ddmmyyyy") == "2016-04-03"
        assert coerce_iso_date("28/02/2026", "ddmmyyyy") == "2026-02-28"
        assert coerce_iso_date("06-08-2008", "ddmmyyyy") == "2008-08-06"

    def test_isodate(self) -> None:
        assert coerce_iso_date("2016-10-05", "isodate") == "2016-10-05"

    def test_year(self) -> None:
        assert coerce_iso_date(2016, "year") == "2016-01-01"
        assert coerce_iso_date("2016", "year") == "2016-01-01"
        assert coerce_iso_date("2026(*)", "year") == "2026-01-01"  # projection marker

    def test_typed_date_passthrough_regardless_of_kind(self) -> None:
        assert coerce_iso_date(pd.Timestamp("2016-10-05"), "excel_serial") == "2016-10-05"
        assert coerce_iso_date(datetime(2016, 10, 5, 9, 0), "auto") == "2016-10-05"
        assert coerce_iso_date(date(2016, 10, 5), "auto") == "2016-10-05"

    def test_blank_returns_none(self) -> None:
        assert coerce_iso_date(None, "isodate") is None
        assert coerce_iso_date("", "ddmmyyyy") is None
        assert coerce_iso_date(np.nan, "excel_serial") is None

    def test_auto_rejects_raw_value(self) -> None:
        with pytest.raises(ValueError):
            coerce_iso_date("2016-10-05", "auto")

    def test_mislabeled_serial_is_rejected_not_silently_wrong(self) -> None:
        # A bare year handed to excel_serial must raise, not produce 1908.
        with pytest.raises(ValueError):
            coerce_iso_date(2016, "excel_serial")

    def test_excel_mixed_handles_serial_and_text(self) -> None:
        # Currency columns mix serial-stored and text (DD/MM/YYYY) dates.
        assert coerce_iso_date(42654, "excel_mixed") == "2016-10-11"
        assert coerce_iso_date("05/01/2024", "excel_mixed") == "2024-01-05"
        assert coerce_iso_date(pd.Timestamp("2020-06-15"), "excel_mixed") == "2020-06-15"


class TestCoerceFloat:
    def test_thousands_separator(self) -> None:
        assert coerce_float("967,838") == 967838.0
        assert coerce_float("1,274,328") == 1274328.0

    def test_decimal_comma(self) -> None:
        assert coerce_float("72,00") == 72.0
        assert coerce_float("12,50") == 12.5

    def test_mixed_separators_comma_is_thousands(self) -> None:
        assert coerce_float("1,234.56") == 1234.56

    def test_null_tokens(self) -> None:
        assert coerce_float("DNT") is None
        assert coerce_float("") is None
        assert coerce_float("n/a") is None
        assert coerce_float(None) is None
        assert coerce_float(np.nan) is None

    def test_plain_numbers(self) -> None:
        assert coerce_float(72.0) == 72.0
        assert coerce_float(101) == 101.0
        assert coerce_float("160.25") == 160.25
