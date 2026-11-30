from __future__ import annotations

from typing import Protocol

from ..config import SearchQuery
from ..models import Job

TIMEOUT = 20


class SourceError(RuntimeError):
    pass


class JobSource(Protocol):
    name: str

    def fetch(self, query: SearchQuery) -> list[Job]: ...
