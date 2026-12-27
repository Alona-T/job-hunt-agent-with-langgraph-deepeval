"""Two LangGraph graphs.

Scan, once per run:

    collect -> screen -(one per job, in parallel)-> read -> select

Application, one per job, saved in SQLite so it survives a restart:

    ask -(no)-> track_rejected
     |
    (yes) -> get_post -> tailor <-> check -> save_cv -> track_applied

`ask` and `get_post` pause the graph with interrupt() until you answer, whether
that takes a minute or a week.
"""

from __future__ import annotations

import logging
import operator
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, TypedDict

from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send, interrupt

from . import cv as cv_tools
from .config import Preferences
from .filters import decide, screen
from .models import Decision, Facts, Job, TailoredCV, Verdict
from .reading import read_with_model, read_with_rules
from .seen import SeenJobs
from .sources import Source, collect
from .store import Store
from .tracker import Tracker

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 2


# --- Scan -----------------------------------------------------------------------------


@dataclass
class ScanDeps:
    sources: list[Source]
    prefs: Preferences
    model: BaseChatModel | None = None
    model_name: str = "rules"
    store: Store | None = None
    seen: SeenJobs | None = None


class ScanState(TypedDict, total=False):
    found: int
    already_seen: int
    to_read: list[Job]
    # Parallel branches write to these two, so they need a reducer.
    decisions: Annotated[list[Decision], operator.add]
    errors: Annotated[list[str], operator.add]
    selected: list[Decision]
    unverified: list[Decision]


class OneJob(TypedDict):
    job: Job


def build_scan(deps: ScanDeps):
    def collect_jobs(state: ScanState) -> ScanState:
        jobs, errors = collect(deps.sources)
        if deps.store:
            jobs = [job for job in jobs if not deps.store.was_shown(job)]
        known = [job for job in jobs if deps.seen and job in deps.seen]
        jobs = [job for job in jobs if job not in known]
        return {"found": len(jobs), "already_seen": len(known), "to_read": jobs, "errors": errors}

    def screen_jobs(state: ScanState) -> ScanState:
        """Title and date need no model, so most jobs stop here for free."""
        results = [(job, screen(job, deps.prefs)) for job in state["to_read"]]
        return {
            "to_read": [job for job, rejected in results if rejected is None],
            "decisions": [rejected for _, rejected in results if rejected],
        }

    def fan_out(state: ScanState):
        return [Send("read", {"job": job}) for job in state["to_read"]] or "select"

    def read_job(state: OneJob) -> ScanState:
        job = state["job"]
        facts, errors = _read(job, deps)
        # After a failed model call there is no decision, so the next scan tries again.
        decisions = [decide(job, facts, deps.prefs)] if facts else []
        return {"decisions": decisions, "errors": errors}

    def select(state: ScanState) -> ScanState:
        decisions = sorted(state.get("decisions", []), key=_newest_first)
        return {
            "selected": [d for d in decisions if d.verdict is Verdict.SELECTED],
            "unverified": [d for d in decisions if d.verdict is Verdict.UNVERIFIED],
        }

    graph = StateGraph(ScanState)
    graph.add_node("collect", collect_jobs)
    graph.add_node("screen", screen_jobs)
    graph.add_node("read", read_job)
    graph.add_node("select", select)
    graph.add_edge(START, "collect")
    graph.add_edge("collect", "screen")
    graph.add_conditional_edges("screen", fan_out, ["read", "select"])
    graph.add_edge("read", "select")
    graph.add_edge("select", END)
    return graph.compile()


def _newest_first(decision: Decision) -> float:
    return -decision.job.posted_at.timestamp() if decision.job.posted_at else 0


def _read(job: Job, deps: ScanDeps) -> tuple[Facts | None, list[str]]:
    # An alert email has no text to read, so it is not worth a model call.
    if deps.model is None or not job.has_details:
        return read_with_rules(job), []
    if deps.store and (known := deps.store.facts(job, deps.model_name)):
        return known, []
    try:
        facts = read_with_model(job, deps.model)
    except Exception as err:  # noqa: BLE001 - each provider raises its own error types
        log.warning("Could not read %s: %s", job.id, err)
        return None, [f"model: {type(err).__name__}, job skipped until the next scan"]
    if deps.store:
        deps.store.save_facts(job, deps.model_name, facts)
    return facts, []


def scan(deps: ScanDeps) -> ScanState:
    return build_scan(deps).invoke({}, {"max_concurrency": 4})


# --- Application ----------------------------------------------------------------------


@dataclass
class ApplicationDeps:
    cv_path: Path
    cvs: Path  # tailored CVs go here
    tracker: Tracker
    model: BaseChatModel | None = None


class ApplicationState(TypedDict, total=False):
    # Plain dicts, because this state is written to disk between steps.
    decision: dict
    answer: str
    tailored: dict
    problems: dict[str, str]
    attempts: int
    restored: int
    pdf_path: str
    status: str


def build_application(deps: ApplicationDeps, checkpointer):
    def master() -> cv_tools.MasterCV:
        return cv_tools.parse_cv(deps.cv_path.read_text(encoding="utf-8"))

    def job_of(state: ApplicationState) -> Job:
        return Job.model_validate(state["decision"]["job"])

    def ask(state: ApplicationState) -> ApplicationState:
        answer = interrupt("yes_or_no")
        if answer not in ("yes", "no"):
            raise ValueError(f"Expected yes or no, got {answer!r}")
        return {"answer": answer}

    def get_post(state: ApplicationState) -> ApplicationState:
        """LinkedIn alerts have no job text, so ask for it. It is needed to tailor the CV."""
        job = job_of(state)
        if job.has_details:
            return {}
        job.description = interrupt("job_text")
        return {"decision": {**state["decision"], "job": job.model_dump(mode="json")}}

    def tailor(state: ApplicationState) -> ApplicationState:
        attempts = state.get("attempts", 0) + 1
        if deps.model is None:
            new = cv_tools.tailor_with_rules(master(), job_of(state))
        else:
            problems = [f"{where}: {what}" for where, what in state.get("problems", {}).items()]
            new = cv_tools.tailor_with_model(master(), job_of(state), deps.model, problems)
        return {"tailored": new.model_dump(), "attempts": attempts}

    def check(state: ApplicationState) -> ApplicationState:
        new = TailoredCV.model_validate(state["tailored"])
        return {"problems": cv_tools.find_problems(master(), new, job_of(state))}

    def after_check(state: ApplicationState) -> str:
        retry = state["problems"] and state["attempts"] < MAX_ATTEMPTS and deps.model
        return "tailor" if retry else "save_cv"

    def save_cv(state: ApplicationState) -> ApplicationState:
        master_cv, problems = master(), state["problems"]
        new = TailoredCV.model_validate(state["tailored"])
        new = cv_tools.restore_originals(master_cv, new, problems)
        path = deps.cvs / cv_tools.file_name(master_cv, job_of(state))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(cv_tools.make_pdf(master_cv, new))
        return {"pdf_path": str(path), "tailored": new.model_dump(), "restored": len(problems)}

    def track_applied(state: ApplicationState) -> ApplicationState:
        feedback = state["tailored"]["feedback"]
        deps.tracker.add_applied(job_of(state), state["decision"]["salary"], feedback)
        return {"status": "applied"}

    def track_rejected(state: ApplicationState) -> ApplicationState:
        deps.tracker.add_rejected(job_of(state), state["decision"]["salary"])
        return {"status": "rejected"}

    graph = StateGraph(ApplicationState)
    for node in (ask, get_post, tailor, check, save_cv, track_applied, track_rejected):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "ask")
    graph.add_conditional_edges(
        "ask", lambda s: s["answer"], {"yes": "get_post", "no": "track_rejected"}
    )
    graph.add_edge("get_post", "tailor")
    graph.add_edge("tailor", "check")
    graph.add_conditional_edges("check", after_check, ["tailor", "save_cv"])
    graph.add_edge("save_cv", "track_applied")
    graph.add_edge("track_applied", END)
    graph.add_edge("track_rejected", END)
    return graph.compile(checkpointer=checkpointer)


class Applications:
    """One paused graph per job, found again by the job's short id."""

    def __init__(self, deps: ApplicationDeps, database: Path | str):
        if database != ":memory:":
            Path(database).parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(database), check_same_thread=False)
        self.graph = build_application(deps, SqliteSaver(connection))

    @staticmethod
    def _config(short_id: str) -> dict:
        return {"configurable": {"thread_id": short_id}}

    def start(self, decision: Decision) -> None:
        """Runs up to the first question. Safe to call twice."""
        config = self._config(decision.job.short_id)
        if not self.graph.get_state(config).created_at:
            self.graph.invoke({"decision": decision.model_dump(mode="json")}, config)

    def waiting_for(self, short_id: str) -> str | None:
        """ "yes_or_no", "job_text", "retry" after a failed step, or None when finished."""
        state = self.graph.get_state(self._config(short_id))
        if not state.next:
            return None
        return state.interrupts[0].value if state.interrupts else "retry"

    def answer(self, short_id: str, text: str) -> ApplicationState:
        return self.graph.invoke(Command(resume=text), self._config(short_id))

    def retry(self, short_id: str) -> ApplicationState:
        """Continues from the step that failed. Finished steps do not run again."""
        return self.graph.invoke(None, self._config(short_id))
