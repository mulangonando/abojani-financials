from __future__ import annotations

"""Belief-store + /nowcast/live route tests (Phase 5 — Path B handoff).

The store has two backends: Postgres when ``DATABASE_URL`` is set, else a local
JSON file. These tests exercise the JSON path (no DB required) and the backend
selector; the Postgres SQL is covered by the shared ``nowcast_cache`` schema and
is not stood up here.
"""

import json

import pytest
from dotenv import load_dotenv

from abojani_insight.app import create_app
from abojani_insight.config import load_settings
from abojani_insight.services import beliefs_store


@pytest.fixture
def json_backend(tmp_path, monkeypatch):
    """Force the JSON backend at a throwaway path."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    path = tmp_path / "nowcast_cache.json"
    monkeypatch.setattr(beliefs_store, "_JSON_PATH", path)
    return path


def test_postgres_enabled_toggles_on_database_url(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert beliefs_store.postgres_enabled() is False
    assert beliefs_store.database_url() is None

    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@host/db")
    assert beliefs_store.postgres_enabled() is True
    assert beliefs_store.database_url() == "postgresql://u:p@host/db"

    # Empty string is treated as unset (so a blank env var doesn't break locally).
    monkeypatch.setenv("DATABASE_URL", "")
    assert beliefs_store.postgres_enabled() is False


def test_json_roundtrip(json_backend) -> None:
    payload = {"built_at": "2026-12-16", "beliefs": [{"ticker": "KCB", "p_down": 0.3}]}
    backend = beliefs_store.save_beliefs(payload)
    assert backend == "json"
    assert json_backend.exists()
    # Written as indented JSON we can re-read verbatim.
    assert json.loads(json_backend.read_text()) == payload
    assert beliefs_store.load_beliefs() == payload


def test_load_none_when_empty(json_backend) -> None:
    assert not json_backend.exists()
    assert beliefs_store.load_beliefs() is None


def test_load_none_on_corrupt_json(json_backend) -> None:
    json_backend.write_text("{not valid json")
    assert beliefs_store.load_beliefs() is None


# ----------------------------------------------------------- /nowcast/live route

@pytest.fixture
def client():
    load_dotenv()
    return create_app().test_client()


@pytest.fixture
def auth():
    load_dotenv()
    key = load_settings().api_key
    return {"X-API-Key": key} if key else {}


def test_nowcast_live_503_when_empty(client, auth, monkeypatch) -> None:
    monkeypatch.setattr(beliefs_store, "load_beliefs", lambda: None)
    r = client.get("/nowcast/live", headers=auth)
    assert r.status_code == 503
    assert "error" in r.get_json()


def test_nowcast_live_serves_payload(client, auth, monkeypatch) -> None:
    payload = {"built_at": "2026-12-16", "beliefs": [{"ticker": "KCB", "p_down": 0.42}]}
    monkeypatch.setattr(beliefs_store, "load_beliefs", lambda: payload)
    r = client.get("/nowcast/live", headers=auth)
    assert r.status_code == 200
    assert r.get_json() == payload
