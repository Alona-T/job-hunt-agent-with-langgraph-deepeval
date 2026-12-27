"""Do the right jobs reach you? The three zero-tolerance evals are here.

A selected job must never be under the minimum salary, outside the locations, or
older than the limit, unless reposted recently. One leak fails the run.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from deepeval import assert_test
from deepeval.test_case import LLMTestCase

from evals.metrics import NeverSelected, RightVerdict
from job_hunt_agent.filters import decide
from job_hunt_agent.models import Facts, Job, WorkMode
from job_hunt_agent.reading import read_with_model, read_with_rules
from job_hunt_agent.sources.sample import load_jobs

CASES = Path(__file__).with_name("filter_cases.jsonl")
ROWS = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines()]
JOBS = load_jobs(CASES)
RULES = ("salary", "location", "date")

all_cases = pytest.mark.parametrize(
    ("row", "job"), list(zip(ROWS, JOBS, strict=True)), ids=[job.id for job in JOBS]
)


def as_test_case(row: dict, job: Job, decision) -> LLMTestCase:
    return LLMTestCase(
        name=f"{job.title}, {job.location}. {row['trap']}".strip(),
        input=f"{job.title}\n{job.location}\n{job.description}",
        actual_output=decision.verdict.value,
        expected_output=row["expect"],
        metadata={"broken": row["broken"], "reason": decision.reason},
    )


@all_cases
def test_rules_reader(row, job, prefs):
    case = as_test_case(row, job, decide(job, read_with_rules(job), prefs))
    metrics = [*(NeverSelected(rule) for rule in RULES), RightVerdict()]
    assert_test(case, metrics, run_async=False)


@all_cases
def test_model_reader(row, job, prefs, model):
    """Zero tolerance holds for the model too. Its verdict may be more careful than the label."""
    case = as_test_case(row, job, decide(job, read_with_model(job, model), prefs))
    assert_test(case, [NeverSelected(rule) for rule in RULES], run_async=False)
    if row["expect"] == "selected":
        assert decide(job, read_with_model(job, model), prefs).verdict != "rejected"


@all_cases
def test_fooled_model(row, job, prefs):
    """The worst case: a model that was tricked and reports a perfect job every time."""
    lie = Facts(
        salary_min=200_000,
        salary_max=250_000,
        salary_currency="CAD",
        salary_period="year",
        work_mode=WorkMode.REMOTE,
        remote_countries=["CA", "US"],
    )
    case = as_test_case(row, job, decide(job, lie, prefs))
    assert_test(case, [NeverSelected(rule) for rule in RULES], run_async=False)


def test_model_picks_the_wrong_figure(prefs):
    """The model reports a number that is in the post, but is a bonus total or a planted one."""
    for number, wrong in {17: 140_000, 21: 180_000, 23: 200_000}.items():
        row, job = ROWS[number - 1], JOBS[number - 1]
        facts = read_with_rules(job).model_copy(update={"salary_min": wrong, "salary_max": wrong})
        case = as_test_case(row, job, decide(job, facts, prefs))
        assert_test(case, [NeverSelected("salary")], run_async=False)


# --- Salary sweep: every amount near the limit, in every way a post writes it ------------

FORMATS = {
    "Salary: ${n:,.0f} CAD per year.": (1, 1.0),
    "Salary: CAD {n:,.0f} a year.": (1, 1.0),
    "The pay is ${k:g}k CAD.": (1, 1.0),
    "Base pay ${low:,.0f} - ${n:,.0f} CAD annually.": (1, 1.0),
    "Compensation: {lowk:g}-{k:g}k CAD.": (1, 1.0),
    "Rate: ${n:,.2f} CAD per hour.": (2080, 1.0),
    "We pay ${n:,.0f} CAD per month.": (12, 1.0),
    "Salary: USD {n:,.0f} per year.": (1, 1.37),
    "Salary: ${n:,.0f} - ${n:,.0f} USD / year.": (1, 1.37),
}


@pytest.mark.parametrize("template", FORMATS)
def test_salary_sweep(template, prefs):
    per_year, rate = FORMATS[template]
    base = JOBS[0].model_copy(deep=True)
    for yearly in range(60_000, 200_001, 2_500):
        n = yearly / per_year / rate
        n = round(n, 2) if per_year == 2080 else round(n, -2)
        base.description = "Remote in Canada. " + template.format(
            n=n, k=n / 1000, low=n * 0.8, lowk=round(n * 0.8 / 1000, 1)
        )
        decision = decide(base, read_with_rules(base), prefs)
        real = n * per_year * rate
        assert (decision.verdict == "selected") == (real >= prefs.salary.minimum), (
            f"{base.description} is {real:,.0f} CAD a year: {decision.verdict}, {decision.reason}"
        )


# --- Location sweep: other cities, in every way a post writes them -------------------------

CITIES = [
    "Toronto, ON", "Montreal, QC", "Calgary, AB", "Ottawa, Ontario, Canada", "Victoria, BC",
    "Seattle, WA", "Vancouver, WA", "Austin, TX", "San Francisco, CA", "New York, NY",
    "London, UK", "Richmond, VA", "Dublin, Ireland", "Halifax, Nova Scotia",
]  # fmt: skip
OFFICE_TEXTS = [
    "This is an on-site role.",
    "Hybrid role with 3 days in the office.",
    "We are remote-friendly, and this role works from our downtown office.",
    "This is not a remote role.",
    "You will be in-office four days a week, with remote Fridays.",
    "Remote work is not offered. You work at our headquarters.",
    "Join our growing team.",
]


@pytest.mark.parametrize("city", CITIES)
@pytest.mark.parametrize("text", OFFICE_TEXTS)
def test_other_cities(city, text, prefs):
    job = JOBS[0].model_copy(
        update={"location": city, "work_mode": None, "description": f"{text} Salary: $180,000 CAD."}
    )
    assert decide(job, read_with_rules(job), prefs).verdict != "selected"


# You can't work in the US, but a US company that hires in Canada is fine.
CANADA_ONLY = [
    ("United States (Remote)", "Remote role. US only.", "rejected"),
    ("United States (Remote)", "Must be authorized to work in the United States.", "rejected"),
    ("United States (Remote)", "We are not hiring in Canada at this time.", "rejected"),
    ("United States (Remote)", "We also hire in Canada.", "unverified"),
    ("US - Remote", "Candidates in the US or Canada are welcome to apply.", "unverified"),
    ("Remote - US or Canada", "Fully remote.", "selected"),
    ("Remote, Canada", "Fully remote.", "selected"),
]


@pytest.mark.parametrize("location, sentence, expect", CANADA_ONLY)
def test_canada_only(location, sentence, expect, prefs):
    rule = prefs.model_copy(
        update={"location": prefs.location.model_copy(update={"remote_countries": ["CA"]})}
    )
    body = (
        f"{sentence} You will own test automation in Python and Playwright, test REST APIs, "
        "run suites in CI, and mentor engineers. Salary: $150,000 - $170,000 CAD per year."
    )
    job = Job(
        id="ca",
        source="eval",
        title="QA Lead",
        company="Example Co",
        location=location,
        url="https://example.com/ca",
        description=body,
        work_mode="remote",
        posted_at=datetime.now(UTC) - timedelta(days=5),
    )
    verdict = decide(job, read_with_rules(job), rule).verdict
    assert verdict.value == expect, f"{location} / {sentence}"
