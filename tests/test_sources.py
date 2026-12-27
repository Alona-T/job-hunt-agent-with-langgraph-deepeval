from datetime import UTC, datetime, timedelta

import requests

from job_hunt_agent.models import Job, WorkMode
from job_hunt_agent.places import countries_in
from job_hunt_agent.sources import collect, merge_duplicates
from job_hunt_agent.sources.apis import Adzuna
from job_hunt_agent.sources.boards import Ashby, Greenhouse, Lever
from job_hunt_agent.sources.linkedin import parse_message
from job_hunt_agent.sources.remote import Himalayas, WeWorkRemotely

SENT = "Sun, 20 Dec 2026 17:24:29 +0000"
ALERT = f"""From: LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>
Date: {SENT}
Subject: $124K-$160K/year: Manager, Quality Assurance at Example Ladder
Content-Type: text/plain; charset=utf-8

Hi Sam,
Example Ladder is hiring for a Manager, Quality Assurance role. This is based on your alert for x.
Manager, Quality Assurance
Example Ladder
United States
View job: https://www.linkedin.com/comm/jobs/view/111/?trackingId=abc&otpToken=secret

---------------------------------------------------------

Lead SDET
Example Soft
Vancouver, BC (Hybrid)
Top applicant
Apply with resume & profile
View job: https://www.linkedin.com/comm/jobs/view/222/?trackingId=abc

---------------------------------------------------------

See all jobs on LinkedIn: https://www.linkedin.com/comm/jobs/search-results/?keywords=x
"""


def test_linkedin_alert():
    first, second = parse_message(ALERT.encode())
    assert (first.title, first.company, first.location) == (
        "Manager, Quality Assurance",
        "Example Ladder",
        "United States",
    )
    assert (first.salary_min, first.salary_max, first.salary_period) == (124_000, 160_000, "year")
    assert first.url == "https://www.linkedin.com/jobs/view/111/"  # no tracking or login tokens
    assert first.posted_at == datetime(2026, 12, 20, 17, 24, 29, tzinfo=UTC)
    assert (second.location, second.work_mode) == ("Vancouver, BC", WorkMode.HYBRID)
    assert second.salary_max is None


def test_greenhouse_uses_the_first_date_and_lowest_range():
    job = Greenhouse("example").parse(
        {
            "id": 1,
            "title": "QA Lead ",
            "location": {"name": "Toronto, ON"},
            "content": "&lt;p&gt;Hi&lt;/p&gt;&lt;p&gt;there&lt;/p&gt;",
            "first_published": "2026-09-01T10:00:00-04:00",
            "updated_at": "2026-12-18T10:00:00-05:00",
            "pay_input_ranges": [
                {"min_cents": 15000000, "max_cents": 18000000, "currency_type": "USD"},
                {"min_cents": 11000000, "max_cents": 12500000, "currency_type": "CAD"},
            ],
        }
    )
    assert job.posted_at.month == 9
    assert (job.salary_max, job.salary_currency, job.salary_period) == (125_000, "CAD", "year")
    assert job.description == "Hi\nthere"


def test_lever():
    job = Lever("example").parse(
        {
            "id": "a",
            "text": "QA Manager",
            "lists": [{"text": "You will", "content": "<li>Lead</li>"}],
            "categories": {"allLocations": ["Vancouver, BC", "Toronto, ON"]},
            "workplaceType": "onsite",
            "createdAt": 1797787469000,
            "salaryRange": {
                "min": 60,
                "max": 80,
                "currency": "CAD",
                "interval": "per-hour-wage",
            },
        }
    )
    assert job.location == "Vancouver, BC; Toronto, ON"
    assert (job.work_mode, job.salary_period, job.posted_at.year) == ("onsite", "hour", 2026)


def test_ashby_adds_region_from_the_address():
    address = {"postalAddress": {"addressRegion": "BC", "addressCountry": "Canada"}}
    job = Ashby("example").parse(
        {
            "id": "a",
            "title": "QA Lead",
            "location": "Vancouver",
            "address": address,
            "secondaryLocations": [{"location": "Remote - US"}],
            "workplaceType": "Hybrid",
            "descriptionPlain": "Hi",
            "publishedAt": "2026-12-01T00:00:00+00:00",
        }
    )
    assert job.location == "Vancouver, BC, Canada; Remote - US"
    assert job.work_mode is WorkMode.HYBRID


def test_remote_boards():
    row = {
        "guid": "g",
        "title": "Senior SDET",
        "companyName": "Example",
        "locationRestrictions": ["Canada", "United States"],
        "description": "<p>Hi</p>",
        "pubDate": 1797802402,
    }
    assert Himalayas.parse(row).remote_countries == ["CA", "US"]
    assert Himalayas.parse({**row, "locationRestrictions": []}).remote_countries == ["*"]
    entry = {"title": "Example: QA Lead", "link": "https://x", "region": "USA Only"}
    job = WeWorkRemotely.parse(entry)
    assert (job.company, job.title, job.remote_countries) == ("Example", "QA Lead", ["US"])


def test_adzuna_guess_is_not_a_salary():
    row = {"id": 1, "salary_min": 150_000, "salary_max": 150_000, "salary_is_predicted": "1"}
    assert Adzuna.parse(row, "CA").salary_max is None
    assert Adzuna.parse({**row, "salary_is_predicted": "0"}, "CA").salary_max == 150_000


def job(id_, location="Remote", description="x" * 300, days=1, company="Example Inc."):
    posted = datetime.now(UTC) - timedelta(days=days)
    return Job(
        id=id_, source="s", title="QA Lead", company=company, location=location,
        description=description, posted_at=posted,
    )  # fmt: skip


def test_merging_keeps_the_text_and_both_dates():
    merged = merge_duplicates(
        [
            job("alert", "Canada", "", days=1),
            job("board", "Vancouver, BC", days=90, company="Example"),
        ]
    )
    assert [m.id for m in merged] == ["board"]
    assert (datetime.now(UTC) - merged[0].posted_at).days == 90
    assert (datetime.now(UTC) - merged[0].reposted_at).days == 1


def test_different_cities_stay_separate():
    assert len(merge_duplicates([job("a", "Toronto, ON"), job("b", "Vancouver, BC")])) == 2


def test_one_broken_source_does_not_stop_the_rest():
    class Broken:
        name = "broken"

        def fetch(self):
            raise requests.ConnectionError("https://api.example.com/?key=SECRET")

    class Works:
        name = "works"

        def fetch(self):
            return [job("a")]

    jobs, errors = collect([Broken(), Works()])
    assert len(jobs) == 1
    assert errors == ["broken: ConnectionError"]


def test_countries():
    assert countries_in("Toronto, ON") == {"CA"}
    assert countries_in("San Jose, CA") == {"US"}
    assert countries_in("Santa Fe, New Mexico") == {"US"}
    assert countries_in("join us") == set()
