"""Every place jobs come from, and the collector that merges them."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

import requests

from ..config import Preferences, Secrets
from ..models import Job
from .apis import Adzuna, JSearch
from .base import Source, SourceError
from .boards import Ashby, Greenhouse, Lever
from .linkedin import LinkedInAlerts
from .remote import Himalayas, WeWorkRemotely

__all__ = ["Source", "collect", "configured_sources"]


def configured_sources(prefs: Preferences, secrets: Secrets) -> list[Source]:
    chosen = prefs.sources
    sources: list[Source] = [
        *(Greenhouse(b) for b in chosen.greenhouse),
        *(Lever(b) for b in chosen.lever),
        *(Ashby(b) for b in chosen.ashby),
    ]
    if chosen.himalayas and prefs.location.remote_countries:
        sources.append(Himalayas(prefs))
    if chosen.weworkremotely:
        sources.append(WeWorkRemotely())
    if secrets.gmail_address and secrets.gmail_app_password:
        sources.append(LinkedInAlerts(secrets.gmail_address, secrets.gmail_app_password))
    if secrets.rapidapi_key:
        sources.append(JSearch(secrets.rapidapi_key, prefs))
    if secrets.adzuna_app_id and secrets.adzuna_app_key:
        sources.append(Adzuna(secrets.adzuna_app_id, secrets.adzuna_app_key, prefs))
    return sources


def collect(sources: list[Source]) -> tuple[list[Job], list[str]]:
    """Fetches all sources in parallel. One that fails is reported; the rest still count."""

    def fetch(source: Source) -> tuple[list[Job], str | None]:
        try:
            return source.fetch(), None
        except requests.RequestException as err:
            # Only the type: the full message can hold a URL with a key in it.
            return [], f"{source.name}: {type(err).__name__}"
        except SourceError as err:
            return [], f"{source.name}: {err}"
        except (KeyError, TypeError, ValueError, AttributeError) as err:
            return [], f"{source.name}: unexpected data ({type(err).__name__}: {err})"

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(fetch, sources))
    jobs = [job for found, _ in results for job in found]
    return merge_duplicates(jobs), [error for _, error in results if error]


def _plain(text: str) -> str:
    text = re.sub(r"\b(inc|ltd|llc|corp|co)\b\.?", "", text.lower())
    return re.sub(r"[^a-z0-9]+", "", text)


def merge_duplicates(jobs: list[Job]) -> list[Job]:
    """The same job on two boards becomes one: the version with the most text.

    Keeps the oldest date as posted and the newest as reposted. Jobs in
    different cities stay separate, except LinkedIn alerts, which carry no text.
    """
    kept: dict[tuple, Job] = {}
    for job in sorted(jobs, key=lambda j: -len(j.description)):
        key = (_plain(job.company), _plain(job.title))
        place = _plain(job.location)
        if not job.has_details:
            twin = next((k for k in kept if k[:2] == key and kept[k].has_details), None)
        else:
            twin = (*key, place) if (*key, place) in kept else None
        if twin is None:
            kept[(*key, place)] = kept.get((*key, place), job)
            twin = (*key, place)
        old = kept[twin]
        dates = [d for d in (old.posted_at, old.reposted_at, job.posted_at, job.reposted_at) if d]
        if dates:
            first, last = min(dates), max(dates)
            update = {"posted_at": first, "reposted_at": last if last > first else None}
            kept[twin] = old.model_copy(update=update)
    return list(kept.values())
