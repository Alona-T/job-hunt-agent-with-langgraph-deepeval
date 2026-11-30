"""The rules that decide what reaches you. Pure functions, so they are easy to test."""

from __future__ import annotations

from . import config
from .models import Bucket, Salary, WorkMode
from .rules import in_vancouver_area, title_matches


def location_ok(work_mode: WorkMode, location: str) -> bool:
    """Remote anywhere; hybrid, onsite or unclear only in Greater Vancouver."""
    if work_mode == WorkMode.REMOTE:
        return True
    return in_vancouver_area(location)


def salary_bucket(salary: Salary) -> Bucket:
    top = salary.top
    if top is None:
        return Bucket.UNKNOWN
    if top < config.HIDE_BELOW:
        return Bucket.HIDDEN
    if top >= config.TOP_FROM:
        return Bucket.TOP
    return Bucket.MAYBE


def decide(
    title: str,
    salary: Salary,
    work_mode: WorkMode,
    location: str,
    fit_score: int,
) -> tuple[Bucket, str | None]:
    """Return the bucket, and why it is hidden when it is."""
    if not title_matches(title):
        return Bucket.HIDDEN, "title is not a target role"
    if not location_ok(work_mode, location):
        return Bucket.HIDDEN, f"{work_mode.value} outside Greater Vancouver"
    bucket = salary_bucket(salary)
    if bucket == Bucket.HIDDEN:
        return bucket, f"salary tops out at CAD {salary.top:,.0f}"
    if fit_score < config.MIN_FIT:
        return Bucket.HIDDEN, f"fit score {fit_score} below {config.MIN_FIT}"
    return bucket, None


BUCKET_ORDER = {Bucket.TOP: 0, Bucket.MAYBE: 1, Bucket.UNKNOWN: 2, Bucket.HIDDEN: 3}


def sort_key(bucket: Bucket, fit_score: int, salary_top: float | None) -> tuple:
    return (BUCKET_ORDER[bucket], -fit_score, -(salary_top or 0))
