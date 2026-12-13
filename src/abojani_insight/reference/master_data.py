from __future__ import annotations

"""Reference / master data (spec Domain 6).

Canonical entity and currency identities, held as seed data in code and
materialized into the ``entity_master`` / ``currency_master`` DB tables. The
seed is the single source of truth for file/company name -> ticker resolution
used by the historical loader.
"""

from dataclasses import dataclass

from abojani_insight.db import get_conn


@dataclass(frozen=True)
class Entity:
    ticker: str
    legal_name: str
    sector: str | None
    aliases: tuple[str, ...]  # source-file name variants that map to this ticker
    fiscal_year_end: str | None = None  # calendar month the reporting year ends


# Confirmed NSE ticker assignments (see plan, 2026-11). ``aliases`` are the
# company-name spellings that appear in the source spreadsheet filenames/headers.
ENTITIES: list[Entity] = [
    Entity("SCOM", "Safaricom PLC", "Telecommunications", ("Safaricom",), "March"),
    Entity("KCB", "KCB Group PLC", "Banking", ("KCB Group", "KCB"), "December"),
    Entity("EQTY", "Equity Group Holdings PLC", "Banking", ("Equity Group", "Equity"), "December"),
    Entity("EABL", "East African Breweries PLC", "Manufacturing", ("EABL",), "June"),
    Entity("ABSA", "Absa Bank Kenya PLC", "Banking", ("Absa",), "December"),
    Entity("BAT", "British American Tobacco Kenya PLC", "Manufacturing", ("BAT", "BAT Kenya"), "December"),
    Entity("BRIT", "Britam Holdings PLC", "Insurance", ("Britam",), "December"),
    Entity("BOC", "BOC Kenya PLC", "Manufacturing", ("BOC",), "December"),
    Entity("CARB", "Carbacid Investments PLC", "Manufacturing", ("Carbacid",), "July"),
    Entity("DTK", "Diamond Trust Bank Kenya PLC", "Banking", ("DTB",), "December"),
    Entity("JUB", "Jubilee Holdings PLC", "Insurance", ("Jubilee", "Jubilee Holdings"), "December"),
    Entity("KUKZ", "Kakuzi PLC", "Agricultural", ("Kakuzi",), "December"),
    Entity("KAPC", "Kapchorua Tea Kenya PLC", "Agricultural", ("Kapchorua Tea",), "March"),
    Entity("KEGN", "KenGen PLC", "Energy", ("KenGen",), "June"),
    Entity("SCBK", "Standard Chartered Bank Kenya PLC", "Banking", ("Standard Chartered", "StanChart Kenya"), "December"),
    Entity("TOTL", "TotalEnergies Marketing Kenya PLC", "Energy", ("Total Energies", "Total Kenya"), "December"),
    Entity("WTK", "Williamson Tea Kenya PLC", "Agricultural", ("Williamson Tea",), "March"),
    Entity("BKG", "BK Group PLC", "Banking", ("BK Group", "BK"), "December"),
    # Companies first appearing in the half-year financials drop (2026-12).
    Entity("COOP", "Co-operative Bank of Kenya PLC", "Banking", ("Coop", "Co-operative Bank"), "December"),
    Entity("IMH", "I&M Group PLC", "Banking", ("I&M", "I&M Group"), "December"),
    Entity("NCBA", "NCBA Group PLC", "Banking", ("NCBA",), "December"),
    Entity("SBIC", "Stanbic Holdings PLC", "Banking", ("Stanbic",), "December"),
]

# Market indices are stored in index_prices_daily, not equities, but we register
# their codes here as reference identities too.
INDEX_CODES: dict[str, str] = {
    "NSE20": "NSE 20 Share Index",
    "NASI": "NSE All Share Index",
}


@dataclass(frozen=True)
class CurrencyPair:
    pair: str
    base: str
    quote: str
    decimals: int


CURRENCIES: list[CurrencyPair] = [
    CurrencyPair("USDKES", "USD", "KES", 4),
    CurrencyPair("EURKES", "EUR", "KES", 4),
    CurrencyPair("GBPKES", "GBP", "KES", 4),
    CurrencyPair("JPYKES", "JPY", "KES", 4),
]


def seed_reference_data() -> None:
    """Materialize entity and currency master tables (idempotent upsert)."""
    with get_conn() as conn:
        for e in ENTITIES:
            conn.execute(
                """
                INSERT INTO entity_master (ticker, legal_name, sector, fiscal_year_end,
                                           listing_status, aliases)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker) DO UPDATE SET
                    legal_name=excluded.legal_name,
                    sector=excluded.sector,
                    fiscal_year_end=excluded.fiscal_year_end,
                    aliases=excluded.aliases
                """,
                (e.ticker, e.legal_name, e.sector, e.fiscal_year_end, "listed", ", ".join(e.aliases)),
            )
        for c in CURRENCIES:
            conn.execute(
                """
                INSERT INTO currency_master (pair, base, quote, decimals)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(pair) DO UPDATE SET
                    base=excluded.base, quote=excluded.quote, decimals=excluded.decimals
                """,
                (c.pair, c.base, c.quote, c.decimals),
            )
        conn.commit()


def known_tickers() -> set[str]:
    return {e.ticker for e in ENTITIES}
