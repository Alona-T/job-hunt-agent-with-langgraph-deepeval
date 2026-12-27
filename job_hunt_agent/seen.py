"""Jobs you already know about from another tracker, so the bot never sends them again.

Put them in data/seen_jobs.csv. Any spreadsheet export works: the file needs a
company column and a title column, and a link column helps. Other columns are
ignored. Git ignores the file.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from urllib.parse import urlsplit

from .filters import title_words
from .models import Job

COMPANY = ("company", "employer", "organization", "organisation")
TITLE = ("title", "role", "position", "job title", "job")
LINK = ("url", "link", "posting", "job url", "job link", "job posting")


def plain_company(text: str) -> str:
    text = re.sub(r"\b(inc|ltd|llc|corp|co|group)\b\.?", "", text.lower())
    text = re.sub(r"\(.*?\)", "", text)  # "Regie.ai (via Syndesus)"
    return re.sub(r"[^a-z0-9]+", "", text)


def plain_link(text: str) -> str:
    parts = urlsplit(text.strip().lower())
    if not parts.netloc:
        return ""
    # Keep the query: indeed.com/viewjob?jk=... names the job. Tracking tags do not.
    query = "&".join(sorted(q for q in parts.query.split("&") if q and not q.startswith("utm_")))
    return (
        parts.netloc.removeprefix("www.") + parts.path.rstrip("/") + (f"?{query}" if query else "")
    )


class SeenJobs:
    def __init__(self, rows: list[dict[str, str]]):
        self.links: set[str] = set()
        self.roles: set[tuple[str, frozenset[str]]] = set()
        self.count = 0
        for row in rows:
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            company = next((row[k] for k in COMPANY if row.get(k)), "")
            title = next((row[k] for k in TITLE if row.get(k)), "")
            link = next((row[k] for k in LINK if row.get(k)), "")
            known = False
            if plain_link(link):
                self.links.add(plain_link(link))
                known = True
            if plain_company(company) and title_words(title):
                self.roles.add((plain_company(company), frozenset(title_words(title))))
                known = True
            self.count += known

    @classmethod
    def from_csv(cls, path: Path | None) -> SeenJobs:
        if path is None or not path.exists():
            return cls([])
        with path.open(newline="", encoding="utf-8-sig") as file:
            return cls(list(csv.DictReader(file)))

    def __contains__(self, job: Job) -> bool:
        if plain_link(job.url) in self.links:
            return True
        return (plain_company(job.company), frozenset(title_words(job.title))) in self.roles

    def __len__(self) -> int:
        return self.count
