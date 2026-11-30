import pytest

from job_hunt_agent import rules
from job_hunt_agent.models import WorkMode


@pytest.mark.parametrize(
    "text, lo, hi",
    [
        ("Salary: $150,000 - $175,000 CAD per year", 150_000, 175_000),
        ("Pay range $135k–$148k.", 135_000, 148_000),
        ("$150-170k", 150_000, 170_000),
        ("Base pay USD 140,000–170,000 per year", 191_800, 232_900),
        ("$60-$70 per hour", 124_800, 145_600),
        ("Rate: $85/hour.", 176_800, 176_800),
        ("Salary: $9,500 per month", 114_000, 114_000),
        ("Base salary: $150,000+.", 150_000, 150_000),
        ("The salary range is 130,000 to 150,000 CAD.", 130_000, 150_000),
    ],
)
def test_salary_from_text(text, lo, hi):
    s = rules.salary_from_text(text)
    assert (s.min_cad, s.max_cad) == (lo, hi)


@pytest.mark.parametrize(
    "text",
    [
        "5+ years of experience; you will join a team of 12 engineers.",
        "No salary listed. Great benefits and 401k matching.",
        "",
    ],
)
def test_no_salary_found(text):
    assert rules.salary_from_text(text).top is None


def test_api_salary_used_and_estimates_ignored(make_job):
    real = make_job(salary_min=50, salary_max=70, salary_period="hour", salary_currency="CAD")
    assert rules.extract_salary(real).max_cad == 145_600
    guess = make_job(salary_min=90_000, salary_max=95_000, salary_is_estimate=True, description="")
    assert rules.extract_salary(guess).top is None


def test_usd_converted():
    assert rules.to_annual_cad(100_000, "USD", "year") == 137_000


@pytest.mark.parametrize(
    "desc, flag, mode",
    [
        ("Fully remote within Canada.", None, WorkMode.REMOTE),
        ("Hybrid, 3 days a week in office.", None, WorkMode.HYBRID),
        ("This is not a remote position.", None, WorkMode.ONSITE),
        ("On-site at our lab.", None, WorkMode.ONSITE),
        ("We build robots.", None, WorkMode.UNKNOWN),
        ("We build robots.", True, WorkMode.REMOTE),
    ],
)
def test_work_mode(make_job, desc, flag, mode):
    assert rules.extract_work_mode(make_job(description=desc, remote_flag=flag)) == mode


@pytest.mark.parametrize(
    "title, ok",
    [
        ("Senior SDET", True),
        ("Applied AI Engineer", True),
        ("Lead Quality Engineer", True),
        ("Senior Software Engineer, Backend", False),
        ("Data Entry Clerk", False),
        ("Aqua Park Attendant", False),  # "qa" must be a whole word
    ],
)
def test_title_matches(title, ok):
    assert rules.title_matches(title) is ok


def test_keyword_fit_prefers_matching_role(make_job, resume):
    good, _ = rules.keyword_fit(make_job(), resume)
    bad, _ = rules.keyword_fit(
        make_job(title="Forklift Operator", description="Drive forklifts in a warehouse."), resume
    )
    assert good > 50 > bad
