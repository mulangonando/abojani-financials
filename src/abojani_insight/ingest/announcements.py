from __future__ import annotations

import re
from datetime import datetime, timezone

import pandas as pd

from abojani_insight.ingest.events import EventRecord


_EVENT_PATTERNS: list[tuple[str, list[str]]] = [
    ("policy_rate_cbr", ["central bank rate", "cbr"]),
    ("liquidity_crr", ["cash reserve ratio", "crr"]),
    ("liquidity_repo", ["repo"]),
    ("liquidity_discount_window", ["discount window"]),
    ("banking_base_lending", ["base lending", "lending rate"]),
    ("treasury_tbill", ["treasury bill", "t-bill", "t bill"]),
    ("treasury_bond", ["treasury bond", "bond auction"]),
    ("macro_inflation", ["inflation"]),
    ("macro_gdp", ["gdp", "gross domestic product"]),
    ("fx_intervention", ["fx intervention", "foreign exchange market"]),
]


def extract_events_from_text(
    raw_text: str,
    source_url: str | None = None,
    decision_date: str | None = None,
) -> list[EventRecord]:
    text = raw_text.strip()
    if not text:
        return []

    normalized = text.lower()
    decision_date = decision_date or _extract_date(normalized) or _today_iso()
    tone = _detect_tone(normalized)

    events: list[EventRecord] = []
    matched = False
    for event_type, keywords in _EVENT_PATTERNS:
        if any(keyword in normalized for keyword in keywords):
            matched = True
            value = _find_percent_after(normalized, keywords)
            delta = _find_delta(normalized)
            events.append(
                EventRecord(
                    event_type=event_type,
                    decision_date=decision_date,
                    effective_date=None,
                    value=value,
                    delta=delta,
                    tone=tone,
                    source_url=source_url,
                    raw_text=text,
                )
            )

    if not matched:
        events.append(
            EventRecord(
                event_type="announcement_other",
                decision_date=decision_date,
                effective_date=None,
                value=None,
                delta=None,
                tone=tone,
                source_url=source_url,
                raw_text=text,
            )
        )

    return events


def parse_announcements_csv(df: pd.DataFrame) -> list[EventRecord]:
    records: list[EventRecord] = []

    for _, row in df.iterrows():
        event_type = _safe_str(row.get("event_type"))
        raw_text = _safe_str(row.get("raw_text"))
        source_url = _safe_str(row.get("source_url"))
        decision_date = _safe_str(row.get("decision_date"))
        effective_date = _safe_str(row.get("effective_date"))
        tone = _safe_str(row.get("tone"))
        value = _safe_float(row.get("value"))
        delta = _safe_float(row.get("delta"))

        if event_type:
            records.append(
                EventRecord(
                    event_type=event_type,
                    decision_date=decision_date or _today_iso(),
                    effective_date=effective_date,
                    value=value,
                    delta=delta,
                    tone=tone,
                    source_url=source_url,
                    raw_text=raw_text,
                )
            )
            continue

        if raw_text:
            records.extend(
                extract_events_from_text(
                    raw_text=raw_text,
                    source_url=source_url,
                    decision_date=decision_date,
                )
            )

    return records


def parse_announcements_json(payload: dict | list[dict]) -> list[EventRecord]:
    items = payload if isinstance(payload, list) else [payload]
    records: list[EventRecord] = []

    for item in items:
        event_type = _safe_str(item.get("event_type"))
        raw_text = _safe_str(item.get("raw_text"))
        source_url = _safe_str(item.get("source_url"))
        decision_date = _safe_str(item.get("decision_date"))
        effective_date = _safe_str(item.get("effective_date"))
        tone = _safe_str(item.get("tone"))
        value = _safe_float(item.get("value"))
        delta = _safe_float(item.get("delta"))

        if event_type:
            records.append(
                EventRecord(
                    event_type=event_type,
                    decision_date=decision_date or _today_iso(),
                    effective_date=effective_date,
                    value=value,
                    delta=delta,
                    tone=tone,
                    source_url=source_url,
                    raw_text=raw_text,
                )
            )
            continue

        if raw_text:
            records.extend(
                extract_events_from_text(
                    raw_text=raw_text,
                    source_url=source_url,
                    decision_date=decision_date,
                )
            )

    return records


def _detect_tone(text: str) -> str | None:
    if re.search(r"\b(raise|increase|hike|tighten)\b", text):
        return "hawkish"
    if re.search(r"\b(cut|lower|decrease|ease)\b", text):
        return "dovish"
    if re.search(r"\b(maintain|hold|unchanged)\b", text):
        return "neutral"
    return None


def _find_percent_after(text: str, keywords: list[str]) -> float | None:
    for keyword in keywords:
        idx = text.find(keyword)
        if idx == -1:
            continue
        window = text[idx : idx + 120]
        match = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%", window)
        if match:
            return float(match.group(1))
    match = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%", text)
    if match:
        return float(match.group(1))
    return None


def _find_delta(text: str) -> float | None:
    match = re.search(
        r"\bby\s+([0-9]+(?:\.[0-9]+)?)\s*(percentage points|pp|bps|%)\b",
        text,
    )
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2)
    if unit == "bps":
        return value / 100
    return value


def _extract_date(text: str) -> str | None:
    for pattern in (r"\b\d{4}-\d{2}-\d{2}\b", r"\b\d{2}/\d{2}/\d{4}\b", r"\b\d{2}-\d{2}-\d{4}\b"):
        match = re.search(pattern, text)
        if not match:
            continue
        candidate = match.group(0)
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(candidate, fmt).date().isoformat()
            except ValueError:
                continue
    return None


def _today_iso() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _safe_float(value: object) -> float | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_str(value: object) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    return text or None
