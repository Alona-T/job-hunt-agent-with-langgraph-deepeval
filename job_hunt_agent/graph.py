"""The LangGraph pipeline.

    collect ──> skip_seen ──┬─(Send per job)─> analyze ──> rank ──> notify ──> END
                            └─(nothing new)─────────────> rank

collect, analyze and notify are the three agents. skip_seen and rank are plain
code. analyze runs once per listing through LangGraph's Send API, so listings
are analyzed in parallel and their results merge through the `analyses` reducer.
"""

from __future__ import annotations

import logging
import operator
from dataclasses import dataclass, field
from typing import Annotated, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from .analyst import Extractor, analyze
from .collector import collect
from .config import SearchQuery
from .models import Analysis, Job
from .policy import sort_key
from .sources import JobSource
from .store import Store

log = logging.getLogger(__name__)


class Notifier(Protocol):
    name: str

    def send(self, analyses: list[Analysis]) -> None: ...


@dataclass
class Deps:
    sources: list[JobSource]
    extractor: Extractor
    notifiers: list[Notifier]
    resume: str
    store: Store | None = None
    query: SearchQuery = field(default_factory=SearchQuery)
    # When True, jobs sent before are analyzed and sent again (useful for demos).
    include_seen: bool = False


class State(TypedDict, total=False):
    jobs: list[Job]
    new_jobs: list[Job]
    errors: Annotated[list[str], operator.add]
    analyses: Annotated[list[Analysis], operator.add]
    shown: list[Analysis]
    sent_to: list[str]


class AnalyzeInput(TypedDict):
    job: Job


def build_graph(deps: Deps):
    def collect_node(state: State) -> State:
        jobs, errors = collect(deps.sources, deps.query)
        return {"jobs": jobs, "errors": errors}

    def skip_seen_node(state: State) -> State:
        jobs = state["jobs"]
        if deps.store is None or deps.include_seen:
            return {"new_jobs": jobs}
        unseen = deps.store.unseen([j.id for j in jobs])
        return {"new_jobs": [j for j in jobs if j.id in unseen]}

    def fan_out(state: State):
        jobs = state.get("new_jobs", [])
        if not jobs:
            return "rank"
        return [Send("analyze", {"job": job}) for job in jobs]

    def analyze_node(inp: AnalyzeInput) -> State:
        return {"analyses": [analyze(inp["job"], deps.resume, deps.extractor)]}

    def rank_node(state: State) -> State:
        shown = [a for a in state.get("analyses", []) if a.shown]
        shown.sort(key=lambda a: sort_key(a.bucket, a.fit_score, a.salary.top))
        return {"shown": shown}

    def notify_node(state: State) -> State:
        shown = state.get("shown", [])
        sent_to, errors = [], []
        for notifier in deps.notifiers:
            try:
                notifier.send(shown)
                sent_to.append(notifier.name)
            except Exception as err:  # noqa: BLE001 - a broken notifier must not lose the run
                log.warning("Notifier %s failed: %s", notifier.name, err)
                errors.append(f"{notifier.name}: {err}")
        if deps.store is not None and sent_to:
            deps.store.mark_sent(
                [
                    (a.job.id, a.job.title, a.job.company, a.job.url, a.bucket.value, a.fit_score)
                    for a in state.get("analyses", [])
                ]
            )
        return {"sent_to": sent_to, "errors": errors}

    g = StateGraph(State)
    g.add_node("collect", collect_node)
    g.add_node("skip_seen", skip_seen_node)
    g.add_node("analyze", analyze_node)
    g.add_node("rank", rank_node)
    g.add_node("notify", notify_node)
    g.add_edge(START, "collect")
    g.add_edge("collect", "skip_seen")
    g.add_conditional_edges("skip_seen", fan_out, ["analyze", "rank"])
    g.add_edge("analyze", "rank")
    g.add_edge("rank", "notify")
    g.add_edge("notify", END)
    return g.compile()


def run(deps: Deps) -> State:
    return build_graph(deps).invoke({})
