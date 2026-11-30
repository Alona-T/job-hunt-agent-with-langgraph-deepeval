"""Adzuna Canada. Free developer keys at developer.adzuna.com.

Adzuna fills in a predicted salary when a posting has none
(salary_is_predicted = "1"). We treat those as no salary, because a guess
should not move a job into the top bucket.
"""

from __future__ import annotations

import requests

from ..config import SearchQuery
from ..models import Job
from .base import TIMEOUT, SourceError

URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/1"


class AdzunaSource:
    name = "adzuna"

    def __init__(self, app_id: str, app_key: str, session: requests.Session | None = None):
        self.app_id = app_id
        self.app_key = app_key
        self.session = session or requests.Session()

    def fetch(self, query: SearchQuery) -> list[Job]:
        jobs: list[Job] = []
        for q in query.queries:
            # One search in Vancouver, one for remote roles anywhere in Canada.
            for what, where in ((q, query.location.split(",")[0]), (f"{q} remote", None)):
                params = {
                    "app_id": self.app_id,
                    "app_key": self.app_key,
                    "what": what,
                    "results_per_page": query.results_per_query,
                    "max_days_old": query.max_days_old,
                    "content-type": "application/json",
                }
                if where:
                    params["where"] = where
                url = URL.format(country=query.country)
                resp = self.session.get(url, params=params, timeout=TIMEOUT)
                if resp.status_code != 200:
                    raise SourceError(f"Adzuna {resp.status_code}: {resp.text[:200]}")
                jobs.extend(parse(row) for row in resp.json().get("results", []))
        return jobs


def parse(row: dict) -> Job:
    return Job(
        id=f"adzuna:{row['id']}",
        source="adzuna",
        title=row.get("title", ""),
        company=(row.get("company") or {}).get("display_name", ""),
        location=(row.get("location") or {}).get("display_name", ""),
        description=row.get("description", ""),
        url=row.get("redirect_url", ""),
        posted_at=row.get("created"),
        salary_min=row.get("salary_min"),
        salary_max=row.get("salary_max"),
        salary_currency="CAD",
        salary_period="year",
        salary_is_estimate=str(row.get("salary_is_predicted", "0")) == "1",
    )
