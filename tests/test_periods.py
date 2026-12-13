from __future__ import annotations

from abojani_insight.services.periods import half_year_label


class TestHalfYearLabel:
    def test_safaricom_sep_is_h1(self) -> None:
        # SCOM half ending 30 Sep 2021 is FY2022 H1 (user convention).
        assert half_year_label("SCOM", "2021-09-30") == "FY22 H1"

    def test_safaricom_march_is_h2(self) -> None:
        assert half_year_label("SCOM", "2022-03-31") == "FY22 H2"

    def test_bank_june_is_h1_december_is_h2(self) -> None:
        assert half_year_label("KCB", "2020-06-30") == "FY20 H1"
        assert half_year_label("KCB", "2020-12-31") == "FY20 H2"

    def test_eabl_december_is_h1(self) -> None:
        # EABL fiscal year ends 30 Jun, so 31 Dec 2017 is FY2018 H1.
        assert half_year_label("EABL", "2017-12-31") == "FY18 H1"

    def test_unknown_ticker_falls_back_to_period_end(self) -> None:
        assert half_year_label("ZZZZ", "2020-06-30") == "2020-06-30"

    def test_bad_date_falls_back(self) -> None:
        assert half_year_label("SCOM", "not-a-date") == "not-a-date"
