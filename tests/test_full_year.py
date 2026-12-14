from __future__ import annotations

import pandas as pd

from abojani_insight.ingest.full_year import (
    FullYearSpec,
    _h2_period,
    derive_h2,
    parse_full_year,
)


class TestH2Period:
    def test_jun_dec_fiscal(self) -> None:
        # Banks/BAT: FY Y = Jan-Dec Y; H1 ends 30 Jun Y; H2 is Jul-Dec Y.
        assert _h2_period("jun", 2020) == ("2020-06-30", "2020-07-01", "2020-12-31")

    def test_dec_jun_fiscal(self) -> None:
        # EABL: FY E = Jul(E-1)-Jun(E); H1 ends 31 Dec (E-1); H2 is Jan-Jun E.
        assert _h2_period("dec", 2018) == ("2017-12-31", "2018-01-01", "2018-06-30")


class TestParseFullYear:
    def _grid(self) -> pd.DataFrame:
        return pd.DataFrame(
            [
                ["", "2020", "2021"],
                ["Total Operating Income", 100.0, 110.0],
                ["Profit Before Tax", 40.0, 44.0],
                ["Profit After Tax", 30.0, 33.0],
            ]
        )

    def test_extracts_years_and_flows(self) -> None:
        spec = FullYearSpec("x.xlsx", "T", "jun", label_col=0, header_row=0,
                            first_period_col=1, unit_scale=1.0)
        out = parse_full_year(self._grid(), spec)
        assert set(out) == {2020, 2021}
        assert out[2020] == {"revenue": 100.0, "profit_before_tax": 40.0, "net_profit": 30.0}

    def test_profit_for_the_year_fallback(self) -> None:
        # EABL-style bottom line "Profit for the year" instead of "Profit after tax".
        grid = pd.DataFrame(
            [["", "2015"], ["Net Sales", 60.0], ["Profit Before Tax", 12.0],
             ["Profit For The Year", 9.0]]
        )
        spec = FullYearSpec("x.xlsx", "EABL", "dec", 0, 0, 1, unit_scale=1.0)
        out = parse_full_year(grid, spec)
        assert out[2015]["net_profit"] == 9.0
        assert out[2015]["revenue"] == 60.0


class TestDeriveH2:
    SPEC = FullYearSpec("x.xlsx", "KCB", "jun", 1, 2, 2)

    def test_subtracts_h1_from_fy(self) -> None:
        fy = {2020: {"net_profit": 50.0, "profit_before_tax": 70.0, "revenue": 200.0}}
        h1 = {"2020-06-30": {"net_profit": 20.0, "profit_before_tax": 30.0, "revenue": 90.0}}
        df, skipped = derive_h2(self.SPEC, fy, h1)
        assert skipped == 0
        row = df.iloc[0]
        assert row["period_end"] == "2020-12-31"
        assert row["net_profit"] == 30.0 and row["profit_before_tax"] == 40.0
        assert row["revenue"] == 110.0

    def test_drops_negative_flow(self) -> None:
        fy = {2020: {"net_profit": 10.0, "revenue": 200.0}}
        h1 = {"2020-06-30": {"net_profit": 20.0, "revenue": 90.0}}  # np would be -10
        df, skipped = derive_h2(self.SPEC, fy, h1)
        assert skipped == 1
        row = df.iloc[0]
        assert pd.isna(row["net_profit"])  # dropped
        assert row["revenue"] == 110.0  # kept

    def test_skips_year_without_matching_h1(self) -> None:
        fy = {2099: {"net_profit": 5.0}}
        df, _ = derive_h2(self.SPEC, fy, h1={})
        assert df.empty

    def test_dec_convention_pairs_prior_december(self) -> None:
        spec = FullYearSpec("e.xlsx", "EABL", "dec", 1, 2, 2)
        fy = {2018: {"net_profit": 10.0}}
        h1 = {"2017-12-31": {"net_profit": 4.0}}
        df, _ = derive_h2(spec, fy, h1)
        assert df.iloc[0]["period_end"] == "2018-06-30"
        assert df.iloc[0]["net_profit"] == 6.0
