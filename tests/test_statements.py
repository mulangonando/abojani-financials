from __future__ import annotations

import pandas as pd

from abojani_insight.ingest.statements import (
    StatementSpec,
    _find_field_row,
    half_year_period,
    parse_statement,
)


class TestHalfYearPeriod:
    def test_jun_four_digit(self) -> None:
        assert half_year_period("1H2016", "jun") == ("2016-01-01", "2016-06-30")
        assert half_year_period("H1 2016", "jun") == ("2016-01-01", "2016-06-30")

    def test_jun_two_digit(self) -> None:
        # "1H14" must yield 2014, not choke on the merged "114" digits.
        assert half_year_period("1H14", "jun") == ("2014-01-01", "2014-06-30")

    def test_sep_safaricom_hy(self) -> None:
        # HY17 = first half of FY2017, ending 30 Sep 2016.
        assert half_year_period("HY17", "sep") == ("2016-04-01", "2016-09-30")

    def test_dec_eabl_serial(self) -> None:
        # 43100 == 2017-12-31 → Jul–Dec 2017.
        assert half_year_period(43100, "dec") == ("2017-07-01", "2017-12-31")

    def test_unparseable(self) -> None:
        assert half_year_period("Units", "jun") is None

    def test_sep_h2_ends_march(self) -> None:
        # HY2022 H2 is Oct 2021 – Mar 2022 (user convention: H2 2022 ends Mar 2022).
        assert half_year_period("HY22", "sep", "H2") == ("2021-10-01", "2022-03-31")
        # H1 of the same fiscal year is unchanged.
        assert half_year_period("HY22", "sep", "H1") == ("2021-04-01", "2021-09-30")

    def test_jun_h2_ends_december(self) -> None:
        assert half_year_period("1H2016", "jun", "H2") == ("2016-07-01", "2016-12-31")

    def test_dec_h2_ends_june_next_year(self) -> None:
        # EABL H1 ends 31 Dec 2017 → H2 ends 30 Jun 2018.
        assert half_year_period(43100, "dec", "H2") == ("2018-01-01", "2018-06-30")

    def test_bad_half_raises(self) -> None:
        import pytest

        with pytest.raises(ValueError):
            half_year_period("HY22", "sep", "H3")


class TestFindFieldRow:
    LABELS = [
        "Total Operating Income",
        "Revenue Growth %",
        "Profit Before Tax and Exceptional Items",
        "Profit Before Tax ",  # trailing space, the real PBT
        "Net Tax",
        "Profit After Tax",
        "Profit after Tax % Change (y.o.y)",
        "Profit Attributable to Shareholders",
    ]

    def test_net_profit_skips_percent_change(self) -> None:
        assert _find_field_row(self.LABELS, "net_profit") == 5

    def test_pbt_skips_exceptional_and_percent(self) -> None:
        assert _find_field_row(self.LABELS, "profit_before_tax") == 3

    def test_revenue_prefers_total_operating_income(self) -> None:
        assert _find_field_row(self.LABELS, "revenue") == 0

    def test_revenue_net_sales_for_eabl(self) -> None:
        assert _find_field_row(["Net Sales", "Gross Profit"], "revenue") == 0


def test_parse_statement_smoke() -> None:
    # Minimal transposed grid: row0 title, row1 blank, row2 period headers,
    # rows below are line items in label column B (index 1), periods from col C.
    grid = pd.DataFrame(
        [
            ["", "", "", ""],
            ["", "", "", ""],
            ["", "units", "1H2015", "1H2016"],
            ["", "Total Operating Income", 10.0, 11.0],
            ["", "Profit Before Tax ", 4.0, 5.0],
            ["", "Profit After Tax", 3.0, 3.5],
        ]
    )
    spec = StatementSpec(path="x.xlsx", ticker="TEST", period_convention="jun")
    out = parse_statement(grid, spec)
    assert list(out["period_end"]) == ["2015-06-30", "2016-06-30"]
    assert list(out["net_profit"]) == [3000.0, 3500.0]  # x1000 billions→millions
    assert list(out["profit_before_tax"]) == [4000.0, 5000.0]
    assert list(out["revenue"]) == [10000.0, 11000.0]
    assert out["ticker"].iloc[0] == "TEST"
