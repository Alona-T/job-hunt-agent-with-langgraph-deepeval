import pytest

from job_hunt_agent.agent import Agent
from job_hunt_agent.config import DATA_DIR, EXAMPLE_SETTINGS, Paths, load_preferences
from job_hunt_agent.sources.sample import SampleJobs


class FakeModel:
    """Stands in for any provider: returns queued answers and keeps the prompts."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts = []

    def with_structured_output(self, schema, method=None):
        self.schema = schema
        return self

    def invoke(self, messages):
        self.prompts.append(messages)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def prefs():
    return load_preferences(EXAMPLE_SETTINGS)


@pytest.fixture
def paths(tmp_path):
    return Paths(DATA_DIR / "master_cv.example.md", tmp_path)


@pytest.fixture
def agent(prefs, paths):
    return Agent(prefs, paths, [SampleJobs()])
