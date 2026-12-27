"""Settings, from two files you own.

- settings.toml: what you are looking for (class Preferences).
- .env: the model choice and secrets (class Secrets).
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, ValidationError

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
EXAMPLE_SETTINGS = ROOT / "settings.example.toml"

load_dotenv(ROOT / ".env")


class ConfigError(Exception):
    """A setup problem the user can fix. The message says how."""


class _Section(BaseModel):
    # A misspelled setting should be an error, not silently ignored.
    model_config = ConfigDict(extra="forbid", frozen=True)


class Titles(_Section):
    include: tuple[str, ...] = Field(min_length=1)
    exclude: tuple[str, ...] = ()


class Location(_Section):
    remote_countries: tuple[str, ...] = ()
    cities: tuple[str, ...] = ()
    region: tuple[str, ...] = ()


class SalaryRule(_Section):
    minimum: float = Field(ge=0)
    currency: str = Field(pattern="^[A-Z]{3}$")
    compare: Literal["top", "bottom"] = "top"
    show_if_not_posted: bool = True
    exchange_rates: dict[str, float] = {}


class Posted(_Section):
    max_age_days: int = Field(ge=1)
    reposted_max_age_days: int = Field(default=30, ge=0)


class Bot(_Section):
    scan_every_hours: float = Field(default=12, gt=0)


class Files(_Section):
    # Where the tracker and the CVs go. Empty means the project's output folder.
    folder: str = ""


class Sources(_Section):
    greenhouse: tuple[str, ...] = ()
    lever: tuple[str, ...] = ()
    ashby: tuple[str, ...] = ()
    himalayas: bool = True
    weworkremotely: bool = True


class Preferences(_Section):
    titles: Titles
    location: Location
    salary: SalaryRule
    posted: Posted
    bot: Bot = Bot()
    files: Files = Files()
    sources: Sources = Sources()


def settings_path() -> Path:
    mine = ROOT / "settings.toml"
    return mine if mine.exists() else EXAMPLE_SETTINGS


def load_preferences(path: Path | None = None) -> Preferences:
    path = path or settings_path()
    try:
        return Preferences(**tomllib.loads(path.read_text(encoding="utf-8")))
    except tomllib.TOMLDecodeError as err:
        raise ConfigError(f"{path.name} is not valid TOML: {err}") from err
    except ValidationError as err:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in err.errors())
        raise ConfigError(f"Problem in {path.name}: {problems}") from err


def _env(name: str):
    return field(default_factory=lambda: os.getenv(name, "").strip(), repr=False)


@dataclass(frozen=True)
class Secrets:
    model: str = _env("MODEL")
    judge_model: str = _env("JUDGE_MODEL")
    telegram_bot_token: str = _env("TELEGRAM_BOT_TOKEN")
    telegram_chat_id: str = _env("TELEGRAM_CHAT_ID")
    gmail_address: str = _env("GMAIL_ADDRESS")
    gmail_app_password: str = _env("GMAIL_APP_PASSWORD")
    rapidapi_key: str = _env("RAPIDAPI_KEY")
    adzuna_app_id: str = _env("ADZUNA_APP_ID")
    adzuna_app_key: str = _env("ADZUNA_APP_KEY")


@dataclass(frozen=True)
class Paths:
    """Where one run reads the CV and keeps its files. The demo has its own folder."""

    cv: Path
    output: Path  # the agent's own memory: jobs.sqlite3
    seen: Path | None = None  # jobs you know from another tracker
    files: Path | None = None  # tracker and CVs; the output folder when empty

    @property
    def documents(self) -> Path:
        return self.files or self.output

    @property
    def tracker(self) -> Path:
        return self.documents / "job_tracker.xlsx"

    @property
    def cvs(self) -> Path:
        return self.documents / "cvs"

    @property
    def database(self) -> Path:
        return self.output / "jobs.sqlite3"

    @classmethod
    def demo(cls) -> Paths:
        return cls(DATA_DIR / "master_cv.example.md", ROOT / "output" / "demo")

    @classmethod
    def real(cls, folder: str = "") -> Paths:
        cv = DATA_DIR / "master_cv.md"
        if not cv.exists():
            raise ConfigError(
                "Add your CV first: cp -n data/master_cv.example.md data/master_cv.md, "
                "then replace the sample text with your own."
            )
        files = Path(folder).expanduser() if folder else None
        if files and not files.parent.exists():
            raise ConfigError(f"[files] folder: {files.parent} does not exist.")
        return cls(cv, ROOT / "output", DATA_DIR / "seen_jobs.csv", files)
