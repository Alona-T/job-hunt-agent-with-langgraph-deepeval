from __future__ import annotations

import json
from pathlib import Path

from ..config import DATA_DIR, SearchQuery
from ..models import Job


class MockSource:
    """Offline listings from a JSON file, so the whole pipeline runs without keys."""

    name = "mock"

    def __init__(self, path: Path = DATA_DIR / "mock_jobs.json"):
        self.path = path

    def fetch(self, query: SearchQuery) -> list[Job]:
        return [Job(**row) for row in json.loads(self.path.read_text())]
