"""Company job boards with public JSON feeds: Greenhouse, Lever and Ashby. No keys."""

from __future__ import annotations

import html

from ..models import Job, WorkMode
from .base import get, to_date, to_text

MODES = {
    "remote": WorkMode.REMOTE,
    "hybrid": WorkMode.HYBRID,
    "onsite": WorkMode.ONSITE,
    "on-site": WorkMode.ONSITE,
}


class Greenhouse:
    def __init__(self, board: str):
        self.board = board
        self.name = f"greenhouse/{board}"

    def fetch(self) -> list[Job]:
        url = f"https://boards-api.greenhouse.io/v1/boards/{self.board}/jobs"
        data = get(url, params={"content": "true", "pay_transparency": "true"}).json()
        return [self.parse(row) for row in data.get("jobs", [])]

    def parse(self, row: dict) -> Job:
        ranges = [r for r in row.get("pay_input_ranges") or [] if r.get("max_cents")]
        pay = min(ranges, key=lambda r: r["max_cents"]) if ranges else {}
        return Job(
            id=f"greenhouse:{self.board}:{row['id']}",
            source="Greenhouse",
            title=row["title"].strip(),
            company=row.get("company_name") or self.board.title(),
            location=(row.get("location") or {}).get("name") or "",
            description=to_text(html.unescape(row.get("content") or "")),
            url=row.get("absolute_url") or "",
            # updated_at changes with every edit, so an old job would look new.
            posted_at=to_date(row.get("first_published")),
            salary_min=(pay.get("min_cents") or 0) / 100 or None,
            salary_max=(pay.get("max_cents") or 0) / 100 or None,
            salary_currency=pay.get("currency_type"),
            salary_period=_period(pay.get("max_cents")),
        )


def _period(cents: int | None) -> str | None:
    if not cents:
        return None
    return "hour" if cents < 50_000 else "year"


class Lever:
    def __init__(self, board: str):
        self.board = board
        self.name = f"lever/{board}"

    def fetch(self) -> list[Job]:
        rows = get(f"https://api.lever.co/v0/postings/{self.board}", params={"mode": "json"}).json()
        return [self.parse(row) for row in rows]

    def parse(self, row: dict) -> Job:
        pay = row.get("salaryRange") or {}
        places = (row.get("categories") or {}).get("allLocations") or [
            (row.get("categories") or {}).get("location") or ""
        ]
        lists = "\n".join(f"{x.get('text')}\n{to_text(x.get('content'))}" for x in row["lists"])
        parts = [row.get("descriptionPlain"), lists, row.get("additionalPlain")]
        interval = (pay.get("interval") or "").lower()
        return Job(
            id=f"lever:{self.board}:{row['id']}",
            source="Lever",
            title=row["text"].strip(),
            company=self.board.title(),
            location="; ".join(places),
            description="\n".join(p for p in parts if p),
            url=row.get("hostedUrl") or "",
            posted_at=to_date(row.get("createdAt")),
            work_mode=MODES.get((row.get("workplaceType") or "").lower()),
            salary_min=pay.get("min"),
            salary_max=pay.get("max"),
            salary_currency=pay.get("currency"),
            salary_period=next(
                (p for p in ("year", "month", "week", "day", "hour") if p in interval), None
            ),
        )


class Ashby:
    def __init__(self, board: str):
        self.board = board
        self.name = f"ashby/{board}"

    def fetch(self) -> list[Job]:
        url = f"https://api.ashbyhq.com/posting-api/job-board/{self.board}"
        data = get(url, params={"includeCompensation": "true"}).json()
        return [self.parse(row) for row in data.get("jobs", []) if row.get("isListed", True)]

    def parse(self, row: dict) -> Job:
        places = [self._place(row)] + [self._place(p) for p in row.get("secondaryLocations") or []]
        tiers = (row.get("compensation") or {}).get("compensationTiers") or []
        pay = [
            c
            for tier in tiers
            for c in tier.get("components") or []
            if c.get("compensationType") == "Salary" and c.get("maxValue")
        ]
        pay = min(pay, key=lambda c: c["maxValue"]) if pay else {}
        interval = (pay.get("interval") or "").lower()
        mode = MODES.get((row.get("workplaceType") or "").lower())
        return Job(
            id=f"ashby:{self.board}:{row['id']}",
            source="Ashby",
            title=row["title"].strip(),
            company=self.board.title(),
            location="; ".join(dict.fromkeys(p for p in places if p)),
            description=row.get("descriptionPlain") or to_text(row.get("descriptionHtml")),
            url=row.get("jobUrl") or "",
            posted_at=to_date(row.get("publishedAt")),
            work_mode=mode or (WorkMode.REMOTE if row.get("isRemote") else None),
            salary_min=pay.get("minValue"),
            salary_max=pay.get("maxValue"),
            salary_currency=pay.get("currencyCode"),
            salary_period=next(
                (p for p in ("year", "month", "week", "day", "hour") if p in interval), None
            ),
        )

    @staticmethod
    def _place(row: dict) -> str:
        """ "Vancouver" alone is ambiguous; the address adds the region and country."""
        name = row.get("location") or ""
        address = (row.get("address") or {}).get("postalAddress") or {}
        extra = [address.get("addressRegion"), address.get("addressCountry")]
        return ", ".join([name, *(e for e in extra if e and e.lower() not in name.lower())])
