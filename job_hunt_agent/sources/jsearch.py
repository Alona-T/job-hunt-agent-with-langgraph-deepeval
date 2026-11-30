"""JSearch on RapidAPI: Google for Jobs results, which include LinkedIn and Indeed postings.

We call the API instead of scraping those sites, which their terms do not allow.
Free tier is about 200 requests a month; one run costs one request per query.
"""

from __future__ import annotations

import requests

from ..config import SearchQuery
from ..models import Job
from .base import TIMEOUT, SourceError

URL = "https://jsearch.p.rapidapi.com/search"
HOST = "jsearch.p.rapidapi.com"


def _date_posted(days: int) -> str:
    if days <= 1:
        return "today"
    if days <= 3:
        return "3days"
    if days <= 7:
        return "week"
    return "month"


class JSearchSource:
    name = "jsearch"

    def __init__(self, api_key: str, session: requests.Session | None = None):
        self.api_key = api_key
        self.session = session or requests.Session()

    def fetch(self, query: SearchQuery) -> list[Job]:
        jobs: list[Job] = []
        for q in query.queries:
            params = {
                "query": f"{q} in Canada",
                "page": "1",
                "num_pages": "1",
                "country": query.country,
                "date_posted": _date_posted(query.max_days_old),
            }
            headers = {"X-RapidAPI-Key": self.api_key, "X-RapidAPI-Host": HOST}
            resp = self.session.get(URL, params=params, headers=headers, timeout=TIMEOUT)
            if resp.status_code != 200:
                raise SourceError(f"JSearch {resp.status_code}: {resp.text[:200]}")
            jobs.extend(parse(row) for row in resp.json().get("data", []))
        return jobs


def parse(row: dict) -> Job:
    location = row.get("job_location") or ", ".join(
        filter(None, [row.get("job_city"), row.get("job_state"), row.get("job_country")])
    )
    period = (row.get("job_salary_period") or "").lower() or None
    return Job(
        id=f"jsearch:{row['job_id']}",
        source="jsearch",
        title=row.get("job_title", ""),
        company=row.get("employer_name", ""),
        location=location,
        description=row.get("job_description", ""),
        url=row.get("job_apply_link") or row.get("job_google_link") or "",
        posted_at=row.get("job_posted_at_datetime_utc"),
        salary_min=row.get("job_min_salary"),
        salary_max=row.get("job_max_salary"),
        salary_currency=row.get("job_salary_currency") or "CAD",
        salary_period=period,
        remote_flag=row.get("job_is_remote"),
    )
