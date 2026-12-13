from __future__ import annotations

import html
import re

import requests


_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<script.*?>.*?</script>", re.IGNORECASE | re.DOTALL)
_STYLE_RE = re.compile(r"<style.*?>.*?</style>", re.IGNORECASE | re.DOTALL)


def fetch_announcement_text(url: str) -> str:
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    return _html_to_text(response.text)


def _html_to_text(content: str) -> str:
    content = _SCRIPT_RE.sub(" ", content)
    content = _STYLE_RE.sub(" ", content)
    content = _TAG_RE.sub(" ", content)
    content = html.unescape(content)
    content = re.sub(r"\s+", " ", content)
    return content.strip()
