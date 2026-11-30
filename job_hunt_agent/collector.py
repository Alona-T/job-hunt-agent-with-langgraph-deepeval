"""The collector agent: ask every configured source, then drop duplicates."""

from __future__ import annotations

import logging
import re

import requests

from .config import SearchQuery, Settings
from .models import Job
from .sources import AdzunaSource, JobSource, JSearchSource, MockSource, SourceError

log = logging.getLogger(__name__)


def configured_sources(settings: Settings, offline: bool = False) -> list[JobSource]:
    if offline:
        return [MockSource()]
    sources: list[JobSource] = []
    if settings.rapidapi_key:
        sources.append(JSearchSource(settings.rapidapi_key))
    if settings.adzuna_app_id and settings.adzuna_app_key:
        sources.append(AdzunaSource(settings.adzuna_app_id, settings.adzuna_app_key))
    if not sources:
        log.warning("No job API keys set; using mock listings")
        sources.append(MockSource())
    return sources


def _dedupe_key(job: Job) -> str:
    """The same posting often appears on several boards under different ids."""
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()  # noqa: E731
    return f"{norm(job.title)}|{norm(job.company)}"


def dedupe(jobs: list[Job]) -> list[Job]:
    seen: dict[str, Job] = {}
    for job in jobs:
        key = _dedupe_key(job)
        current = seen.get(key)
        # Keep the copy with the most information: a real salary, then the longer text.
        if current is None or _richness(job) > _richness(current):
            seen[key] = job
    return list(seen.values())


def _richness(job: Job) -> tuple[bool, int]:
    has_salary = job.salary_max is not None and not job.salary_is_estimate
    return has_salary, len(job.description)


def collect(sources: list[JobSource], query: SearchQuery) -> tuple[list[Job], list[str]]:
    jobs: list[Job] = []
    errors: list[str] = []
    for source in sources:
        try:
            found = source.fetch(query)
            log.info("%s returned %d listings", source.name, len(found))
            jobs.extend(found)
        except (SourceError, requests.RequestException) as err:
            # One source failing should not stop the digest.
            errors.append(f"{source.name}: {err}")
            log.warning("Source %s failed: %s", source.name, err)
    return dedupe(jobs), errors
