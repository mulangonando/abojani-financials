from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Iterator

from abojani_insight.config import load_settings

SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_type TEXT NOT NULL,
        decision_date TEXT NOT NULL,
        effective_date TEXT,
        value REAL,
        delta REAL,
        tone TEXT,
        source_url TEXT,
        raw_text TEXT,
        ingested_at TEXT NOT NULL,
        UNIQUE(event_type, decision_date, source_url, raw_text)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS fx_rates_daily (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        pair TEXT NOT NULL,
        date TEXT NOT NULL,
        rate REAL NOT NULL,
        source TEXT,
        ingested_at TEXT NOT NULL,
        UNIQUE(pair, date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS financials_half_year (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticker TEXT NOT NULL,
        period_start TEXT NOT NULL,
        period_end TEXT NOT NULL,
        report_date TEXT,
        net_profit REAL,
        profit_before_tax REAL,
        revenue REAL,
        eps REAL,
        ingested_at TEXT NOT NULL,
        UNIQUE(ticker, period_start, period_end)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS equities_prices_daily (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticker TEXT NOT NULL,
        date TEXT NOT NULL,
        close REAL NOT NULL,
        volume REAL,
        source TEXT,
        ingested_at TEXT NOT NULL,
        UNIQUE(ticker, date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS policy_rates_daily (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source TEXT NOT NULL,
        series TEXT NOT NULL,
        date TEXT NOT NULL,
        value REAL NOT NULL,
        unit TEXT,
        ingested_at TEXT NOT NULL,
        UNIQUE(source, series, date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS index_prices_daily (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        index_code TEXT NOT NULL,
        date TEXT NOT NULL,
        value REAL NOT NULL,
        source TEXT,
        ingested_at TEXT NOT NULL,
        UNIQUE(index_code, date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS entity_master (
        ticker TEXT PRIMARY KEY,
        legal_name TEXT,
        sector TEXT,
        fiscal_year_end TEXT,
        listing_status TEXT,
        aliases TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS currency_master (
        pair TEXT PRIMARY KEY,
        base TEXT NOT NULL,
        quote TEXT NOT NULL,
        decimals INTEGER
    )
    """,
    # --- Phase 5 step 3: event harvester (see event_harvester.md) -------------
    """
    CREATE TABLE IF NOT EXISTS company_announcements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticker TEXT NOT NULL,
        announcement_type TEXT NOT NULL,
        event_date TEXT NOT NULL,
        effective_from TEXT,
        effective_until TEXT,
        tone TEXT,
        magnitude REAL,
        headline TEXT,
        source_url TEXT,
        source_name TEXT,
        confidence REAL,
        raw_excerpt TEXT,
        content_hash TEXT,
        ingest_run_id INTEGER,
        ingested_at TEXT NOT NULL,
        UNIQUE(ticker, announcement_type, event_date, content_hash)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ingest_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source TEXT NOT NULL,
        dataset TEXT,
        query TEXT,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        status TEXT,
        rows_in INTEGER,
        rows_loaded INTEGER,
        rows_rejected INTEGER,
        checksum TEXT,
        error TEXT
    )
    """,
]


# Idempotent column migrations: (table, column, column_def). ``CREATE TABLE IF
# NOT EXISTS`` cannot add a column to a table that already exists, so new columns
# on existing tables must be applied explicitly.
COLUMN_MIGRATIONS = [
    ("equities_prices_daily", "adj_vwap", "REAL"),
    # Phase 5 step 3: event persistence (stock/flow) + provenance on `events`.
    ("events", "magnitude", "REAL"),
    ("events", "source_name", "TEXT"),
    ("events", "confidence", "REAL"),
    ("events", "effective_from", "TEXT"),
    ("events", "effective_until", "TEXT"),
]


def _apply_column_migrations(conn: sqlite3.Connection) -> None:
    for table, column, column_def in COLUMN_MIGRATIONS:
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {column_def}")


def init_db() -> None:
    settings = load_settings()
    os.makedirs(os.path.dirname(settings.db_path), exist_ok=True)
    with sqlite3.connect(settings.db_path) as conn:
        for statement in SCHEMA_STATEMENTS:
            conn.execute(statement)
        _apply_column_migrations(conn)
        conn.commit()


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    settings = load_settings()
    conn = sqlite3.connect(settings.db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()
