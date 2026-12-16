"""Shared belief store for the live nowcast (Phase 5 — Path B handoff).

The scheduled recompute (cron/worker) and the web service run on **separate Render
services that cannot share a disk**, so the daily belief is handed over through a
shared store. This module is that store, scoped deliberately narrow: **only the live
nowcast belief** goes to Postgres — the bulk historical corpus stays the shipped
read-only SQLite (it is static, so it needs no migration). The same table is where the
future event harvester will write (`event_harvester.md`).

Backend selection is by env:
- ``DATABASE_URL`` set  → **Postgres** (psycopg3). The cron `save()`s; the web `load()`s.
- unset (local / tests / Path A) → a **JSON file** (`data/nowcast_cache.json`), so
  everything works with no database.

psycopg is imported lazily, so importing this module (and the whole app) never requires
a database driver when running on the JSON path.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

_JSON_PATH = Path(__file__).resolve().parents[3] / "data" / "nowcast_cache.json"
_TABLE = "nowcast_cache"
_KEY = "latest"


def database_url() -> str | None:
    url = os.getenv("DATABASE_URL")
    return url or None


def postgres_enabled() -> bool:
    return database_url() is not None


# --------------------------------------------------------------------- postgres

def _connect():
    import psycopg  # lazy — only needed on the Postgres path
    return psycopg.connect(database_url())


def _ensure_table(conn) -> None:
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {_TABLE} ("
        "key TEXT PRIMARY KEY, payload TEXT NOT NULL, built_at TEXT NOT NULL)"
    )


def save_to_postgres(payload: dict[str, Any]) -> None:
    """Upsert the latest belief payload into Postgres (idempotent, single row)."""
    blob = json.dumps(payload)
    built_at = str(payload.get("built_at", ""))
    with _connect() as conn:
        _ensure_table(conn)
        conn.execute(
            f"INSERT INTO {_TABLE} (key, payload, built_at) VALUES (%s, %s, %s) "
            "ON CONFLICT (key) DO UPDATE SET payload = EXCLUDED.payload, "
            "built_at = EXCLUDED.built_at",
            (_KEY, blob, built_at),
        )
        conn.commit()


def _load_from_postgres() -> dict | None:
    with _connect() as conn:
        _ensure_table(conn)
        row = conn.execute(
            f"SELECT payload FROM {_TABLE} WHERE key = %s", (_KEY,)
        ).fetchone()
    return json.loads(row[0]) if row else None


# ------------------------------------------------------------------------- json

def _load_from_json() -> dict | None:
    if not _JSON_PATH.exists():
        return None
    try:
        return json.loads(_JSON_PATH.read_text())
    except (json.JSONDecodeError, OSError):
        return None


# ---------------------------------------------------------------------- public

def save_beliefs(payload: dict[str, Any]) -> str:
    """Persist the payload to the active backend. Returns the backend name."""
    if postgres_enabled():
        save_to_postgres(payload)
        return "postgres"
    _JSON_PATH.write_text(json.dumps(payload, indent=2))
    return "json"


def load_beliefs() -> dict | None:
    """Read the latest belief payload from the active backend (None if absent)."""
    return _load_from_postgres() if postgres_enabled() else _load_from_json()


__all__ = ["postgres_enabled", "database_url", "save_beliefs", "save_to_postgres",
           "load_beliefs"]
