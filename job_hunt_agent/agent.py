"""Connects the two graphs to your settings. The bot and the terminal both use this."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime

from .config import Paths, Preferences, Secrets, load_preferences
from .cv import parse_cv
from .graph import ApplicationDeps, Applications, ScanDeps, ScanState, scan
from .llm import load_model
from .models import Decision, WorkMode
from .seen import SeenJobs
from .sources import Source, configured_sources
from .store import Store
from .tracker import Tracker


class Agent:
    def __init__(
        self,
        prefs: Preferences,
        paths: Paths,
        sources: list[Source],
        model=None,
        model_name: str = "rules",
    ):
        self.paths = paths
        parse_cv(paths.cv.read_text(encoding="utf-8"))  # report a broken CV now, not after a yes
        self.store = Store(paths.database)
        self.seen = SeenJobs.from_csv(paths.seen)
        self.scan_deps = ScanDeps(sources, prefs, model, model_name, self.store, self.seen)
        self.applications = Applications(
            ApplicationDeps(paths.cv, paths.cvs, Tracker(paths.tracker), model), paths.database
        )

    @classmethod
    def from_settings(cls, secrets: Secrets) -> Agent:
        prefs = load_preferences()
        model = load_model(secrets.model) if secrets.model else None
        sources = configured_sources(prefs, secrets)
        return cls(prefs, Paths.real(prefs.files.folder), sources, model, secrets.model or "rules")

    def scan(self) -> ScanState:
        return scan(self.scan_deps)

    def open(self, decision: Decision) -> None:
        self.applications.start(decision)


def describe(decision: Decision) -> str:
    job = decision.job
    place = job.location or "Location not given"
    if decision.work_mode is not WorkMode.UNKNOWN and decision.work_mode not in place.lower():
        place += f" ({decision.work_mode})"
    lines = [job.title, job.company, place, f"Salary: {decision.salary}"]
    again = f", reposted {_age(job.reposted_at)}" if job.reposted_at else ""
    lines.append(f"Posted: {_age(job.posted_at)}{again}, {job.source}")
    if decision.reason:
        lines.append(f"Check: {decision.reason}")
    return "\n".join([*lines, job.url]).strip()


def _age(posted: datetime | None) -> str:
    if posted is None:
        return "date unknown"
    days = max((datetime.now(UTC) - posted).days, 0)
    return {0: "today", 1: "yesterday"}.get(days, f"{days} days ago")


def summary(state: ScanState) -> str:
    text = (
        f"{len(state['selected'])} new matches out of {state['found']} jobs. "
        f"{len(state['unverified'])} more need a look from you."
    )
    if seen := state.get("already_seen"):
        text += f" Skipped {seen} you already have in your skip list."
    if errors := state.get("errors"):
        text += "\nProblems:\n" + "\n".join(
            f"- {error}" + (f" ({count} times)" if count > 1 else "")
            for error, count in Counter(errors).most_common(10)
        )
    return text
