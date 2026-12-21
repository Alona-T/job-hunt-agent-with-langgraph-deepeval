"""Made-up jobs for `job-hunt demo`. Dates are relative, so they never go stale."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..config import DATA_DIR
from ..models import Job


def load_jobs(path: Path, now: datetime | None = None) -> list[Job]:
    now = now or datetime.now(UTC)
    jobs = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            row = row.get("job", row)
            for name, key in (("posted_at", "days_ago"), ("reposted_at", "reposted_days_ago")):
                days = row.pop(key, None)
                row[name] = None if days is None else now - timedelta(days=days)
            jobs.append(Job(**row))
    return jobs


class SampleJobs:
    name = "sample jobs"

    def fetch(self) -> list[Job]:
        return load_jobs(DATA_DIR / "sample_jobs.jsonl")
