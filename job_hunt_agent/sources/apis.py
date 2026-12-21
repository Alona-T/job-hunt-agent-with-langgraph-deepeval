"""Optional job APIs that need a key: JSearch (Google for Jobs) and Adzuna."""

from __future__ import annotations

from ..config import Preferences
from ..models import Job, WorkMode
from .base import get, to_date


class JSearch:
    """One request per title and country. The free tier allows about 200 a month."""

    name = "jsearch"

    def __init__(self, key: str, prefs: Preferences):
        self.key, self.prefs = key, prefs

    def fetch(self) -> list[Job]:
        jobs = []
        headers = {"X-RapidAPI-Key": self.key, "X-RapidAPI-Host": "jsearch.p.rapidapi.com"}
        for title in self.prefs.titles.include:
            for country in self.prefs.location.remote_countries or ("US",):
                params = {"query": title, "country": country.lower(), "date_posted": "month"}
                url = "https://jsearch.p.rapidapi.com/search"
                rows = get(url, params=params, headers=headers).json()["data"]
                jobs += [self.parse(row) for row in rows]
        return jobs

    @staticmethod
    def parse(row: dict) -> Job:
        parts = [row.get("job_city"), row.get("job_state"), row.get("job_country")]
        return Job(
            id=f"jsearch:{row['job_id']}",
            source="JSearch",
            title=row.get("job_title") or "",
            company=row.get("employer_name") or "",
            location=", ".join(p for p in parts if p),
            description=row.get("job_description") or "",
            url=row.get("job_apply_link") or row.get("job_google_link") or "",
            posted_at=to_date(row.get("job_posted_at_datetime_utc")),
            work_mode=WorkMode.REMOTE if row.get("job_is_remote") else None,
            salary_min=row.get("job_min_salary"),
            salary_max=row.get("job_max_salary"),
            salary_currency=row.get("job_salary_currency"),
            salary_period=(row.get("job_salary_period") or "").lower() or None,
        )


class Adzuna:
    name = "adzuna"

    def __init__(self, app_id: str, app_key: str, prefs: Preferences):
        self.app_id, self.app_key, self.prefs = app_id, app_key, prefs

    def fetch(self) -> list[Job]:
        jobs = []
        for country in self.prefs.location.remote_countries or ("US",):
            for title in self.prefs.titles.include:
                params = {
                    "app_id": self.app_id,
                    "app_key": self.app_key,
                    "what": title,
                    "results_per_page": 50,
                    "max_days_old": self.prefs.posted.max_age_days,
                }
                url = f"https://api.adzuna.com/v1/api/jobs/{country.lower()}/search/1"
                rows = get(url, params=params).json().get("results", [])
                jobs += [self.parse(row, country) for row in rows]
        return jobs

    @staticmethod
    def parse(row: dict, country: str) -> Job:
        # Adzuna predicts a salary when a post has none. A guess counts as no salary.
        guessed = str(row.get("salary_is_predicted", "0")) == "1"
        area = (row.get("location") or {}).get("area") or []
        return Job(
            id=f"adzuna:{row['id']}",
            source="Adzuna",
            title=row.get("title") or "",
            company=(row.get("company") or {}).get("display_name") or "",
            location=", ".join(reversed(area)),
            description=row.get("description") or "",
            url=row.get("redirect_url") or "",
            posted_at=to_date(row.get("created")),
            salary_min=None if guessed else row.get("salary_min"),
            salary_max=None if guessed else row.get("salary_max"),
            salary_currency={"CA": "CAD", "US": "USD", "GB": "GBP"}.get(country.upper()),
            salary_period="year",
        )
