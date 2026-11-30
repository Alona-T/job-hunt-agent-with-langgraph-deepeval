"""Search preferences and thresholds in one place.

The filtering rules live here and in code, not in a prompt, so the evals can
check them and a model can never quietly relax them.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

MODEL = "claude-opus-5-5"

# Salary buckets, in CAD per year. A listing is judged by the top of its range,
# because that is what a strong candidate can negotiate toward.
HIDE_BELOW = 130_000
TOP_FROM = 150_000

# Rough conversions to an annual CAD figure. Good enough for bucketing, not payroll.
HOURS_PER_YEAR = 2080
USD_TO_CAD = 1.37
PERIOD_MULTIPLIER = {
    "year": 1,
    "month": 12,
    "week": 52,
    "day": 260,
    "hour": HOURS_PER_YEAR,
}

# Hybrid and onsite roles are only kept in Greater Vancouver.
VANCOUVER_AREA = (
    "vancouver",
    "burnaby",
    "richmond",
    "north vancouver",
    "west vancouver",
    "new westminster",
    "coquitlam",
    "surrey",
)

# Job titles worth looking at. Matching is case-insensitive substring.
TARGET_TITLES = (
    "qa",
    "quality",
    "test",
    "sdet",
    "automation",
    "ai engineer",
    "applied ai",
    "llm",
    "machine learning",
    "ml engineer",
    "genai",
    "generative ai",
)

# A listing must score at least this (0-100) against the resume to be sent.
MIN_FIT = 50


@dataclass(frozen=True)
class SearchQuery:
    """What the collector asks the job APIs for."""

    queries: tuple[str, ...] = (
        "Senior QA Engineer",
        "SDET",
        "QA Automation Lead",
        "Applied AI Engineer",
        "AI Engineer LLM",
    )
    country: str = "ca"
    location: str = "Vancouver, BC"
    max_days_old: int = 7
    results_per_query: int = 20


@dataclass(frozen=True)
class Settings:
    anthropic_api_key: str = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""))
    rapidapi_key: str = field(default_factory=lambda: os.getenv("RAPIDAPI_KEY", ""))
    adzuna_app_id: str = field(default_factory=lambda: os.getenv("ADZUNA_APP_ID", ""))
    adzuna_app_key: str = field(default_factory=lambda: os.getenv("ADZUNA_APP_KEY", ""))
    telegram_bot_token: str = field(default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", ""))
    telegram_chat_id: str = field(default_factory=lambda: os.getenv("TELEGRAM_CHAT_ID", ""))
    smtp_host: str = field(default_factory=lambda: os.getenv("SMTP_HOST", ""))
    smtp_port: int = field(default_factory=lambda: int(os.getenv("SMTP_PORT", "587") or 587))
    smtp_user: str = field(default_factory=lambda: os.getenv("SMTP_USER", ""))
    smtp_password: str = field(default_factory=lambda: os.getenv("SMTP_PASSWORD", ""))
    digest_to: str = field(default_factory=lambda: os.getenv("DIGEST_TO", ""))
    db_path: Path = field(
        default_factory=lambda: Path(os.getenv("JOB_HUNT_DB", str(ROOT / "job_hunt.sqlite3")))
    )

    @property
    def has_llm(self) -> bool:
        return bool(self.anthropic_api_key)


def resume_path() -> Path:
    """Your real resume if it exists, otherwise the committed sample."""
    real = DATA_DIR / "resume.md"
    return real if real.exists() else DATA_DIR / "resume.example.md"
