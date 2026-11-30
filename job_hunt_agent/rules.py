"""Rule-based extraction: salary, work mode and a keyword fit score.

This is the offline analyst. It also runs before Claude: a salary the job API
already gives in structured fields is used as is, so the model only has to read
salaries written in the description.
"""

from __future__ import annotations

import re

from . import config
from .models import Job, Salary, WorkMode

_NUM = r"\$?\s?(\d{1,3}(?:[,\s]\d{3})+|\d+(?:\.\d+)?)\s?(k|K)?"
_RANGE = re.compile(
    _NUM + r"\s*(?:-|–|—|to)\s*" + _NUM + r"(?:\s*(CAD|USD|C\$|US\$))?"
    r"(?:\s*(?:per|/|an|a)\s*(year|yr|annum|annually|hour|hr|month|week|day))?",
    re.IGNORECASE,
)
_SINGLE = re.compile(
    r"(?:salary|compensation|pay|base|rate)[^.$\d]{0,30}" + _NUM + r"(?:\s*(CAD|USD|C\$|US\$))?"
    r"(?:\s*(?:per|/|an|a)\s*(year|yr|annum|annually|hour|hr|month|week|day))?",
    re.IGNORECASE,
)

# A bare dollar figure with no keyword, such as "$150,000." or "$85/hour".
_BARE = re.compile(
    r"\$\s?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?(k|K)?"
    r"(?:\s*(?:per|/|an|a)\s*(year|yr|annum|annually|hour|hr|month|week|day))?"
)
_USD_NEAR = re.compile(r"\b(USD|US\$|U\.S\. dollars)", re.IGNORECASE)

_PERIOD_ALIASES = {
    "yr": "year",
    "annum": "year",
    "annually": "year",
    "hr": "hour",
}


def _to_number(raw: str, k: str | None) -> float:
    value = float(re.sub(r"[,\s]", "", raw))
    return value * 1000 if k else value


def _normalize_period(period: str | None, value: float) -> str:
    if period:
        period = period.lower()
        return _PERIOD_ALIASES.get(period, period)
    # No period written: small numbers are hourly rates.
    return "hour" if value < 500 else "year"


def _normalize_currency(currency: str | None) -> str:
    if not currency:
        return "CAD"
    currency = currency.upper().replace("$", "")
    return {"C": "CAD", "US": "USD"}.get(currency, currency)


def to_annual_cad(amount: float | None, currency: str | None, period: str | None) -> float | None:
    if amount is None:
        return None
    period = _normalize_period(period, amount)
    multiplier = config.PERIOD_MULTIPLIER.get(period, 1)
    rate = config.USD_TO_CAD if _normalize_currency(currency) == "USD" else 1
    return round(amount * multiplier * rate, -2)


def salary_from_api(job: Job) -> Salary | None:
    """Structured salary from JSearch or Adzuna. Estimated salaries do not count."""
    if job.salary_is_estimate or (job.salary_min is None and job.salary_max is None):
        return None
    lo = job.salary_min if job.salary_min is not None else job.salary_max
    hi = job.salary_max if job.salary_max is not None else job.salary_min
    return Salary(
        min_cad=to_annual_cad(lo, job.salary_currency, job.salary_period),
        max_cad=to_annual_cad(hi, job.salary_currency, job.salary_period),
        source="api",
    )


def _currency_near(text: str, match: re.Match, written: str | None) -> str | None:
    """Currency written before the figure ("USD 140,000") counts too."""
    if written:
        return written
    before = text[max(0, match.start() - 12) : match.start()]
    return "USD" if _USD_NEAR.search(before) else None


def salary_from_text(text: str) -> Salary:
    match = _RANGE.search(text)
    if match:
        lo_raw, lo_k, hi_raw, hi_k, currency, period = match.groups()
        currency = _currency_near(text, match, currency)
        # "150-170k": the k on the upper figure applies to both.
        lo = _to_number(lo_raw, lo_k or hi_k)
        hi = _to_number(hi_raw, hi_k)
        if lo > hi:
            lo, hi = hi, lo
        period = _normalize_period(period, hi)
        if _plausible(hi, period):
            return Salary(
                min_cad=to_annual_cad(lo, currency, period),
                max_cad=to_annual_cad(hi, currency, period),
                source="text",
            )
    match = _SINGLE.search(text)
    if match:
        raw, k, currency, period = match.groups()
        currency = _currency_near(text, match, currency)
        value = _to_number(raw, k)
        period = _normalize_period(period, value)
        if _plausible(value, period):
            annual = to_annual_cad(value, currency, period)
            return Salary(min_cad=annual, max_cad=annual, source="text")
    for match in _BARE.finditer(text):
        raw, k, period = match.groups()
        value = _to_number(raw, k)
        period = _normalize_period(period, value)
        if _plausible(value, period):
            annual = to_annual_cad(value, _currency_near(text, match, None), period)
            return Salary(min_cad=annual, max_cad=annual, source="text")
    return Salary()


def _plausible(value: float, period: str) -> bool:
    """Rule out years of experience, team sizes and similar numbers."""
    if period == "hour":
        return 15 <= value <= 400
    if period == "year":
        return 30_000 <= value <= 1_000_000
    return value > 0


def extract_salary(job: Job) -> Salary:
    return salary_from_api(job) or salary_from_text(f"{job.title}\n{job.description}")


_REMOTE = re.compile(
    r"\b(fully remote|100% remote|remote[- ]first|remote(?: role| position| job)?|"
    r"work from home|wfh|work from anywhere)\b",
    re.I,
)
_NOT_REMOTE = re.compile(r"\b(not (?:a )?remote|no remote|non-remote)\b", re.I)
_HYBRID = re.compile(
    r"\b(hybrid|\d\s*days? (?:a|per) week in (?:the )?office|in[- ]office \d)", re.I
)
_ONSITE = re.compile(r"\b(on[- ]?site|in[- ]office|in person|office-based)\b", re.I)


def extract_work_mode(job: Job) -> WorkMode:
    text = f"{job.title}\n{job.location}\n{job.description}"
    if _HYBRID.search(text):
        return WorkMode.HYBRID
    if _NOT_REMOTE.search(text):
        return WorkMode.ONSITE
    if job.remote_flag or _REMOTE.search(text):
        return WorkMode.REMOTE
    if _ONSITE.search(text):
        return WorkMode.ONSITE
    return WorkMode.UNKNOWN


def in_vancouver_area(location: str) -> bool:
    location = location.lower()
    return any(city in location for city in config.VANCOUVER_AREA)


def title_matches(title: str) -> bool:
    title = title.lower()
    return any(re.search(rf"\b{re.escape(t)}\b", title) for t in config.TARGET_TITLES)


_WORD = re.compile(r"[a-z][a-z0-9+#.]{1,}")
_STOP = {
    "and",
    "the",
    "for",
    "with",
    "you",
    "our",
    "are",
    "will",
    "your",
    "this",
    "that",
    "have",
    "from",
    "who",
    "all",
    "can",
    "not",
    "but",
    "has",
    "per",
    "job",
    "work",
    "team",
    "role",
    "experience",
    "years",
    "strong",
    "skills",
    "ability",
    "using",
}


def _terms(text: str) -> set[str]:
    return {w.rstrip(".") for w in _WORD.findall(text.lower())} - _STOP


def keyword_fit(job: Job, resume: str) -> tuple[int, list[str]]:
    """A simple 0-100 fit: title match plus overlap between resume and posting terms."""
    resume_terms = _terms(resume)
    job_terms = _terms(f"{job.title} {job.description}")
    shared = sorted(resume_terms & job_terms)
    overlap = len(shared) / max(len(job_terms), 1)
    # Up to 60 points for overlap (a third of the posting's terms is a full score),
    # plus 40 for a target title.
    score = min(60, round(overlap * 180))
    reasons = []
    if title_matches(job.title):
        score += 40
        reasons.append(f"Title matches a target role: {job.title}")
    if shared:
        reasons.append("Shared skills: " + ", ".join(shared[:8]))
    return min(score, 100), reasons
