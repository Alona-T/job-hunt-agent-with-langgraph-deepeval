from __future__ import annotations

import html
import re
from datetime import UTC, datetime
from typing import Protocol

import requests

from ..models import Job

TIMEOUT = 30
HEADERS = {"User-Agent": "job-hunt-agent"}


class SourceError(RuntimeError):
    pass


class Source(Protocol):
    name: str

    def fetch(self) -> list[Job]: ...


def get(url: str, **kwargs) -> requests.Response:
    kwargs.setdefault("headers", HEADERS)
    response = requests.get(url, timeout=TIMEOUT, **kwargs)
    if response.status_code != 200:
        raise SourceError(f"HTTP {response.status_code}")
    return response


def to_text(raw: str | None) -> str:
    """HTML to plain text, keeping line breaks between paragraphs and list items."""
    text = re.sub(r"(?i)<(?:br|/p|/li|/h\d|/div|/ul)[^>]*>", "\n", raw or "")
    text = html.unescape(re.sub(r"<[^>]+>", "", text)).replace("\xa0", " ")
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def to_date(value: str | int | float | None) -> datetime | None:
    if not value:
        return None
    if isinstance(value, int | float):
        seconds = value / 1000 if value > 1e11 else value
        return datetime.fromtimestamp(seconds, UTC)
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return date if date.tzinfo else date.replace(tzinfo=UTC)
