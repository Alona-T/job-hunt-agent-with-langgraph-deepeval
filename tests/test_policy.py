import pytest

from job_hunt_agent.models import Bucket, Salary, WorkMode
from job_hunt_agent.policy import decide, location_ok, salary_bucket


@pytest.mark.parametrize(
    "top, bucket",
    [
        (None, Bucket.UNKNOWN),
        (129_999, Bucket.HIDDEN),
        (130_000, Bucket.MAYBE),
        (149_999, Bucket.MAYBE),
        (150_000, Bucket.TOP),
        (250_000, Bucket.TOP),
    ],
)
def test_salary_bucket_edges(top, bucket):
    assert salary_bucket(Salary(min_cad=top, max_cad=top)) == bucket


def test_range_judged_by_its_top():
    assert salary_bucket(Salary(min_cad=120_000, max_cad=155_000)) == Bucket.TOP


@pytest.mark.parametrize(
    "mode, location, ok",
    [
        (WorkMode.REMOTE, "Toronto, ON", True),
        (WorkMode.HYBRID, "Vancouver, BC", True),
        (WorkMode.ONSITE, "Burnaby, BC", True),
        (WorkMode.HYBRID, "Toronto, ON", False),
        (WorkMode.ONSITE, "Seattle, WA", False),
        (WorkMode.UNKNOWN, "Ottawa, ON", False),
        (WorkMode.UNKNOWN, "North Vancouver, BC", True),
    ],
)
def test_location_rule(mode, location, ok):
    assert location_ok(mode, location) is ok


def test_decide_reasons():
    s = Salary(min_cad=160_000, max_cad=160_000)
    assert decide("Data Clerk", s, WorkMode.REMOTE, "", 90)[0] == Bucket.HIDDEN
    assert decide("SDET", s, WorkMode.REMOTE, "", 10) == (Bucket.HIDDEN, "fit score 10 below 50")
    assert decide("SDET", s, WorkMode.REMOTE, "", 90) == (Bucket.TOP, None)
