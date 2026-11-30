from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class WorkMode(StrEnum):
    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"
    UNKNOWN = "unknown"


class Bucket(StrEnum):
    TOP = "top"  # CAD 150k+
    MAYBE = "maybe"  # CAD 130k-150k
    UNKNOWN = "unknown"  # no salary posted
    HIDDEN = "hidden"  # under CAD 130k, or fails location / role / fit


class Job(BaseModel):
    """A listing as the collector found it, normalized across sources."""

    id: str
    source: str
    title: str
    company: str
    location: str = ""
    description: str = ""
    url: str = ""
    posted_at: str | None = None
    # Structured salary fields from the API, when it has them.
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    salary_is_estimate: bool = False
    remote_flag: bool | None = None


class Salary(BaseModel):
    """Annual salary in CAD. Both ends are None when the listing has none."""

    min_cad: float | None = None
    max_cad: float | None = None
    source: str = "none"  # "api", "text", "llm" or "none"

    @property
    def top(self) -> float | None:
        return self.max_cad if self.max_cad is not None else self.min_cad


class Extraction(BaseModel):
    """What Claude is asked to return for one listing (structured output)."""

    salary_min: float | None = Field(
        description="Lowest salary stated in the posting, as written. null if none is stated."
    )
    salary_max: float | None = Field(
        description="Highest salary stated. Same as salary_min for a single figure. null if none."
    )
    salary_currency: str | None = Field(description="ISO code such as CAD or USD, or null.")
    salary_period: str | None = Field(description="One of year, month, week, day, hour, or null.")
    work_mode: WorkMode = Field(
        description="remote, hybrid or onsite as the posting describes it; unknown if unclear."
    )
    city: str | None = Field(description="City of the office, or null for fully remote.")
    fit_score: int = Field(
        ge=0, le=100, description="How well the candidate's resume fits this role, 0-100."
    )
    fit_reasons: list[str] = Field(
        description="Two or three short reasons for the score, strongest first."
    )


class Analysis(BaseModel):
    job: Job
    salary: Salary
    work_mode: WorkMode
    fit_score: int
    fit_reasons: list[str] = []
    bucket: Bucket
    hidden_reason: str | None = None

    @property
    def shown(self) -> bool:
        return self.bucket != Bucket.HIDDEN
