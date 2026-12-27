"""Decides which jobs reach you. Plain code, so a model or a posting cannot bend it.

Three rules must never fail: a selected job is never below your minimum salary,
never outside your locations, and never older than your limit. When a fact is
missing, or two readings of it disagree, the job is UNVERIFIED, not selected.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from .config import Location, Posted, Preferences, SalaryRule, Titles
from .models import Decision, Facts, Job, Verdict, WorkMode
from .places import CA_PROVINCES, US_STATES, countries_in, has_word, is_country_only, split_places
from .reading import _WHERE, guess_period, only_total_pay, plausible_pay, read_with_rules

PER_YEAR = {"year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080}
PERIOD_WORDS = {"annual": "year", "yearly": "year", "hourly": "hour", "monthly": "month"}


class Reject(Exception):
    pass


class Unverified(Exception):
    pass


# --- Title -------------------------------------------------------------------------

_SAME = [
    (r"\bsr\b\.?", "senior"),
    (r"\bquality assurance\b", "qa"),
    (r"\bsoftware (?:development )?engineer(?:ing)? in test\b", "sdet"),
    (r"\bmgr\b\.?", "manager"),
    (r"\bjr\b\.?", "junior"),
]


def title_words(title: str) -> set[str]:
    title = title.lower()
    for pattern, word in _SAME:
        title = re.sub(pattern, word, title)
    # "Senior Software QA Engineer" and "Senior QA Engineer" are the same job.
    return set(re.findall(r"[a-z0-9+#]+", title)) - {"software", "of", "the", "and"}


def title_matches(title: str, rule: Titles) -> bool:
    words = title_words(title)
    if any(title_words(w) <= words for w in rule.exclude):
        return False
    return any(title_words(w) <= words for w in rule.include)


# --- Date ----------------------------------------------------------------------------


def check_date(job: Job, rule: Posted, now: datetime) -> None:
    if job.posted_at is None:
        raise Unverified("no posting date")
    age = _days_since(job.posted_at, now)
    if age <= rule.max_age_days:
        return
    if job.reposted_at is None:
        raise Reject(f"posted {age:.0f} days ago")
    repost_age = _days_since(job.reposted_at, now)
    if rule.reposted_max_age_days == 0 or repost_age > rule.reposted_max_age_days:
        raise Reject(f"posted {age:.0f} days ago, reposted {repost_age:.0f} days ago")


def _days_since(date: datetime, now: datetime) -> float:
    date = date if date.tzinfo else date.replace(tzinfo=UTC)
    return (now - date) / timedelta(days=1)


# --- Location ------------------------------------------------------------------------


def in_your_cities(place: str, rule: Location) -> bool | None:
    """True or False, or None for a bare city name that several regions share."""
    for city in rule.cities:
        match = re.search(rf"(?<!\w){re.escape(city)}(?!\w)", place, re.I)
        if not match:
            continue
        rest = place[: match.start()] + " " + place[match.end() :]
        if any(has_word(r, rest) for r in rule.region):
            return True
        regions = [*US_STATES, *US_STATES.values(), *CA_PROVINCES, *CA_PROVINCES.values()]
        if any(has_word(r, rest) for r in regions) or countries_in(rest):
            # "Vancouver, Canada" is fine, "Vancouver, WA" is not.
            home = countries_in(", ".join(rule.region) + f", x, {rule.region[0]}")
            named_region = any(has_word(r, rest) for r in regions)
            return not named_region and bool(home & countries_in(rest))
        return None
    return False


def check_location(job: Job, facts: Facts, rule: Location) -> WorkMode:
    mode = _work_mode(job, facts)
    places = split_places(job.location)
    nearby = [in_your_cities(p, rule) for p in places]
    if True in nearby:
        return mode  # remote, hybrid or onsite: all fine in your own cities
    if mode is WorkMode.REMOTE:
        if not rule.remote_countries:
            raise Reject("remote, and you turned remote jobs off")
        countries = _remote_countries(job, facts)
        if not countries:
            raise Unverified("remote, but the post does not say from which countries")
        if countries & {*rule.remote_countries, "*"}:
            return mode
        said = _also_open_to(job, set(rule.remote_countries))
        if said:
            # The location says one country, the text names one of yours. Let a person check.
            raise Unverified(
                f"listed as remote from {', '.join(sorted(countries))}, but the post says: {said}"
            )
        raise Reject(f"remote, but only from {', '.join(sorted(countries))}")
    if None in nearby:
        raise Unverified(f"{job.location}: the post does not say which region")
    if not places or all(is_country_only(p) for p in places):
        raise Unverified(f"work mode is {mode}, and the post does not name a city")
    if mode is WorkMode.UNKNOWN:
        raise Reject(f"{job.location}, and the post does not say it is remote")
    raise Reject(f"{mode} in {job.location}")


_HIRING = re.compile(r"\b(hire|hiring|hires|employ|open to|considered|welcome)\b", re.I)
_NOT = re.compile(r"\b(not|no|cannot|can't|unable|excluding|except)\b", re.I)


def _also_open_to(job: Job, wanted: set[str]) -> str:
    """A sentence that says people in one of your countries can apply, or ""."""
    for sentence in re.split(r"(?<=[.!?])\s+|\n", job.description):
        if not (countries_in(sentence) & wanted) or _NOT.search(sentence):
            continue
        if _WHERE.search(sentence) or _HIRING.search(sentence):
            sentence = sentence.strip()
            return sentence if len(sentence) <= 120 else sentence[:117] + "..."
    return ""


def _work_mode(job: Job, facts: Facts) -> WorkMode:
    office = (WorkMode.HYBRID, WorkMode.ONSITE)
    stated = job.work_mode
    if stated is None and re.search(r"\b(remote|distributed)\b", job.location, re.I):
        stated = WorkMode.REMOTE
    if stated in office:
        return stated
    if WorkMode.REMOTE not in (stated, facts.work_mode):
        return facts.work_mode
    # A board or a model calls it remote. Nothing in the text may point to an office.
    for reading in (facts, read_with_rules(job)):
        if reading.work_mode in office:
            raise Unverified(f"called remote, but the post also sounds {reading.work_mode}")
    return WorkMode.REMOTE


def _remote_countries(job: Job, facts: Facts) -> set[str]:
    if job.remote_countries is not None:
        return set(job.remote_countries)
    # A location field that names a country outweighs the description.
    return countries_in(job.location) or {c.upper() for c in facts.remote_countries}


# --- Salary --------------------------------------------------------------------------


def check_salary(job: Job, facts: Facts, rule: SalaryRule) -> str:
    """Returns the salary as text. Every figure we have must pass, not just one."""
    readings = []
    if job.salary_max or job.salary_min:
        readings.append(
            (job.salary_min, job.salary_max, job.salary_currency, job.salary_period or "year")
        )
    by_rules = read_with_rules(job)
    for source in (facts, by_rules):
        if source.salary_max or source.salary_min:
            readings.append(
                (
                    source.salary_min,
                    source.salary_max,
                    source.salary_currency,
                    source.salary_period,
                )
            )
    if not readings:
        if only_total_pay(job.description):
            raise Unverified("the post gives total pay, not the base salary")
        if rule.show_if_not_posted:
            return "Not posted"
        raise Reject("no salary posted")
    # The board's own figures are the most reliable, then the reader's.
    texts = []
    for index, (low, high, currency, period) in enumerate(readings):
        low, high = low or high, high or low
        low, high = min(low, high), max(low, high)
        period = (period or guess_period(high)).lower()
        period = PERIOD_WORDS.get(period, period)
        if period not in PER_YEAR or not plausible_pay(high, period):
            raise Unverified(f"unclear salary: {high:g} per {period}")
        rate, name = _exchange_rate(job, currency, rule)
        amount = (high if rule.compare == "top" else low) * PER_YEAR[period] * rate
        text = _salary_text(low, high, name, period)
        if amount < rule.minimum:
            if index == 0:
                raise Reject(f"pays {text}, below your minimum")
            raise Unverified(f"unclear salary: the post also mentions {text}")
        texts.append(text)
    if not (job.salary_max or job.salary_min) and not _figure_in_text(readings[0], job):
        raise Unverified("the salary the model read is not in the post")
    return texts[0]


def _exchange_rate(job: Job, currency: str | None, rule: SalaryRule) -> tuple[float, str]:
    rates = {rule.currency: 1.0, **rule.exchange_rates}
    if currency:
        code = currency.upper()
        if code not in rates:
            raise Unverified(f"paid in {code}, and settings.toml has no rate for it")
        return rates[code], code
    # A plain "$". Use the country when there is only one, otherwise the lower value.
    dollars = {"CA": "CAD", "US": "USD"}
    countries = countries_in(job.location)
    if len(countries) == 1 and dollars.get(next(iter(countries))) in rates:
        code = dollars[next(iter(countries))]
        return rates[code], code
    known = [c for c in dollars.values() if c in rates]
    if not known:
        raise Unverified("the salary has no currency")
    return min(rates[c] for c in known), "$"


def _figure_in_text(reading: tuple, job: Job) -> bool:
    figure = reading[1] or reading[0]
    text = re.sub(r"(?<=\d)[, ](?=\d{3})", "", f"{job.title} {job.description}".lower())
    options = [f"{figure:.10g}", f"{figure:.2f}", f"{figure / 1000:g}k", f"{figure / 1000:g} k"]
    return any(re.search(rf"(?<![\d.]){re.escape(o)}(?!\d)", text) for o in options)


def _salary_text(low: float, high: float, currency: str, period: str) -> str:
    amounts = f"{high:,.0f}" if low == high else f"{low:,.0f}-{high:,.0f}"
    return f"{amounts} {currency}/{period}"


# --- All of it -----------------------------------------------------------------------


def screen(job: Job, prefs: Preferences, now: datetime | None = None) -> Decision | None:
    """Title and date only. Runs before the reader, so those jobs cost no model call."""
    if not title_matches(job.title, prefs.titles):
        return Decision(job=job, verdict=Verdict.REJECTED, reason="title is not on your list")
    try:
        check_date(job, prefs.posted, now or datetime.now(UTC))
    except Reject as err:
        return Decision(job=job, verdict=Verdict.REJECTED, reason=str(err))
    except Unverified:
        pass  # decide() reports it together with the other checks
    return None


def decide(job: Job, facts: Facts, prefs: Preferences, now: datetime | None = None) -> Decision:
    if early := screen(job, prefs, now):
        return early
    result = Decision(job=job, verdict=Verdict.SELECTED)
    unverified = []

    def location() -> None:
        result.work_mode = check_location(job, facts, prefs.location)

    def salary() -> None:
        result.salary = check_salary(job, facts, prefs.salary)

    def date() -> None:
        check_date(job, prefs.posted, now or datetime.now(UTC))

    for check in (location, salary, date):
        try:
            check()
        except Reject as err:
            result.verdict, result.reason = Verdict.REJECTED, str(err)
            return result
        except Unverified as err:
            unverified.append(str(err))
    if unverified:
        result.verdict, result.reason = Verdict.UNVERIFIED, "; ".join(unverified)
    return result
