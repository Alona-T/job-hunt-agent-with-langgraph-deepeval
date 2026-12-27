from __future__ import annotations

import hashlib
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class WorkMode(StrEnum):
    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"
    UNKNOWN = "unknown"


class Job(BaseModel):
    """A posting as a source gave it. Structured fields are None when it did not say."""

    id: str
    source: str
    title: str
    company: str
    location: str = ""
    description: str = ""
    url: str = ""
    posted_at: datetime | None = None  # the first time it was listed
    reposted_at: datetime | None = None  # the latest, when it was listed again
    work_mode: WorkMode | None = None
    remote_countries: list[str] | None = None  # two-letter codes, or "*" for anywhere
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None

    @property
    def short_id(self) -> str:
        """Telegram button data is limited to 64 bytes, so buttons carry a short hash."""
        return hashlib.sha256(self.id.encode()).hexdigest()[:12]

    @property
    def has_details(self) -> bool:
        return len(self.description) >= 200


class Facts(BaseModel):
    """What the model reports about one posting (structured output)."""

    salary_min: float | None = Field(
        description="Lowest base salary stated, as written. null if none is stated."
    )
    salary_max: float | None = Field(
        description="Highest base salary stated. Same as salary_min for a single figure."
    )
    salary_currency: str | None = Field(
        description="ISO code if the post makes the currency clear, otherwise null."
    )
    salary_period: str | None = Field(description="year, month, week, day, hour, or null.")
    work_mode: WorkMode = Field(description="Where the work really happens.")
    remote_countries: list[str] = Field(
        description="For remote jobs, two-letter codes of the countries a person may work from. "
        '["*"] if anywhere. Empty if the post does not say or the job is not remote.'
    )


class Verdict(StrEnum):
    SELECTED = "selected"
    REJECTED = "rejected"
    # Might fit, but a fact we need is missing. Listed separately, never as a match.
    UNVERIFIED = "unverified"


class Decision(BaseModel):
    job: Job
    verdict: Verdict
    reason: str = ""
    work_mode: WorkMode = WorkMode.UNKNOWN
    salary: str = "Not posted"


class TailoredBullet(BaseModel):
    id: str = Field(description="The id of the master CV bullet this rewords, such as r1b2.")
    text: str = Field(description="The reworded bullet, one line where possible.")


class TailoredCV(BaseModel):
    """What the model returns when it tailors the CV (structured output)."""

    summary: str = Field(description="3 to 4 lines, no pronouns.")
    skill_order: list[str] = Field(description="All skill group ids, most relevant first.")
    bullets: list[TailoredBullet] = Field(description="Chosen bullets, best first in each role.")
    feedback: str = Field(
        description="One or two short sentences: what matches best, and must-haves the CV lacks."
    )
