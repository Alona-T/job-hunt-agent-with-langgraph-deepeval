from __future__ import annotations

import pytest

from job_hunt_agent.models import Job


@pytest.fixture
def make_job():
    def _make(**kw) -> Job:
        base = {
            "id": "t:1",
            "source": "test",
            "title": "Senior QA Automation Engineer",
            "company": "Acme",
            "location": "Vancouver, BC",
            "description": "Python, pytest, Playwright, CI with GitHub Actions.",
        }
        base.update(kw)
        return Job(**base)

    return _make


@pytest.fixture
def resume() -> str:
    return "Lead QA Engineer. Python, pytest, Playwright, GitHub Actions, LangGraph, LLM evals."
