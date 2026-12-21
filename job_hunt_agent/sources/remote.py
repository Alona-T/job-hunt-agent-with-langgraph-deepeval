"""Remote-only boards with public feeds: Himalayas and We Work Remotely. No keys."""

from __future__ import annotations

from email.utils import parsedate_to_datetime

import feedparser

from ..config import Preferences
from ..models import Job, WorkMode
from ..places import ANYWHERE, countries_in
from .base import get, to_date, to_text


class Himalayas:
    name = "himalayas"

    def __init__(self, prefs: Preferences):
        self.titles = prefs.titles.include
        self.countries = prefs.location.remote_countries

    def fetch(self) -> list[Job]:
        jobs: dict[str, Job] = {}
        for title in self.titles:
            for country in self.countries:
                data = get(
                    "https://himalayas.app/jobs/api/search", params={"q": title, "country": country}
                ).json()
                for row in data.get("jobs", []):
                    job = self.parse(row)
                    jobs[job.id] = job
        return list(jobs.values())

    @staticmethod
    def parse(row: dict) -> Job:
        places = [p if isinstance(p, str) else p["name"] for p in row["locationRestrictions"] or []]
        codes = set().union(*(countries_in(p) or {p} for p in places)) if places else {"*"}
        return Job(
            id=f"himalayas:{row['guid']}",
            source="Himalayas",
            title=row["title"].strip(),
            company=row.get("companyName") or "",
            location="Remote" + (f" ({', '.join(places)})" if places else ""),
            description=to_text(row.get("description")),
            url=row.get("applicationLink") or row["guid"],
            posted_at=to_date(row.get("pubDate")),
            work_mode=WorkMode.REMOTE,
            remote_countries=sorted(codes),
            salary_min=row.get("minSalary"),
            salary_max=row.get("maxSalary"),
            salary_currency=row.get("currency"),
            salary_period=row.get("salaryPeriod"),
        )


class WeWorkRemotely:
    name = "weworkremotely"

    def fetch(self) -> list[Job]:
        feed = feedparser.parse(get("https://weworkremotely.com/remote-jobs.rss").content)
        return [self.parse(entry) for entry in feed.entries]

    @staticmethod
    def parse(entry: dict) -> Job:
        company, _, title = entry["title"].partition(": ")
        region = entry.get("region") or ""
        posted = entry.get("published")
        countries = ["*"] if ANYWHERE.search(region) else sorted(countries_in(region))
        return Job(
            id=f"wwr:{entry.get('id') or entry['link']}",
            source="We Work Remotely",
            title=title or entry["title"],
            company=company if title else "",
            location=f"Remote ({region})" if region else "Remote",
            description=to_text(entry.get("summary")),
            url=entry["link"],
            posted_at=parsedate_to_datetime(posted) if posted else None,
            work_mode=WorkMode.REMOTE,
            remote_countries=countries or None,
        )
