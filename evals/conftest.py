import os

# Before DeepEval is imported: no usage data, and only this project's own .env.
os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "1")
os.environ.setdefault("DEEPEVAL_DISABLE_DOTENV", "1")

import pytest  # noqa: E402

from job_hunt_agent.config import EXAMPLE_SETTINGS, Paths, Secrets, load_preferences  # noqa: E402
from job_hunt_agent.cv import parse_cv  # noqa: E402
from job_hunt_agent.llm import load_model  # noqa: E402


def pytest_addoption(parser):
    parser.addoption(
        "--with-model", action="store_true", help="also run the evals that call MODEL from .env"
    )


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--with-model"):
        items[:] = [item for item in items if "model" not in item.fixturenames]


@pytest.fixture(scope="session")
def prefs():
    # Always the example settings, because the labels were written for them.
    return load_preferences(EXAMPLE_SETTINGS)


@pytest.fixture(scope="session")
def master():
    return parse_cv(Paths.demo().cv.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def model():
    choice = Secrets().model
    if not choice:
        pytest.fail("Set MODEL in .env first")
    return load_model(choice)


@pytest.fixture(scope="session")
def judge():
    from evals.judge import Judge

    return Judge(Secrets().judge_model or Secrets().model)
