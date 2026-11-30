from job_hunt_agent.analyst import RuleExtractor, analyze
from job_hunt_agent.graph import Deps, run
from job_hunt_agent.models import Bucket, Extraction, WorkMode
from job_hunt_agent.notifiers import format_digest
from job_hunt_agent.sources import MockSource
from job_hunt_agent.store import Store


class Recorder:
    name = "recorder"

    def __init__(self):
        self.batches = []

    def send(self, analyses):
        self.batches.append(analyses)


def deps(tmp_path, resume, **kw):
    return Deps(
        sources=[MockSource()],
        extractor=RuleExtractor(),
        notifiers=[kw.pop("notifier", Recorder())],
        resume=resume,
        store=Store(tmp_path / "t.sqlite3"),
        **kw,
    )


def test_pipeline_ranks_and_skips_seen(tmp_path, resume):
    rec = Recorder()
    d = deps(tmp_path, resume, notifier=rec)
    state = run(d)
    shown = state["shown"]
    assert shown, "mock data should produce matches"
    order = {Bucket.TOP: 0, Bucket.MAYBE: 1, Bucket.UNKNOWN: 2}
    assert [order[a.bucket] for a in shown] == sorted(order[a.bucket] for a in shown)
    assert all(a.bucket != Bucket.HIDDEN for a in shown)
    assert state["sent_to"] == ["recorder"]

    # Second run: everything was seen, so nothing new is analyzed or sent.
    again = run(d)
    assert again.get("analyses", []) == [] and rec.batches[-1] == []


def test_failing_notifier_is_reported_not_raised(tmp_path, resume):
    class Broken:
        name = "broken"

        def send(self, analyses):
            raise ConnectionError("down")

    state = run(deps(tmp_path, resume, notifier=Broken()))
    assert state["errors"] == ["broken: down"] and state["sent_to"] == []


class FakeClaude:
    """Stands in for ClaudeExtractor so the merge logic is tested without an API key."""

    name = "claude"

    def __init__(self, extraction):
        self.extraction = extraction

    def extract(self, job, resume):
        return self.extraction


def test_api_salary_beats_model_salary(make_job, resume):
    job = make_job(salary_min=150_000, salary_max=170_000, salary_period="year")
    ex = Extraction(
        salary_min=90_000,
        salary_max=95_000,
        salary_currency="CAD",
        salary_period="year",
        work_mode=WorkMode.HYBRID,
        city="Vancouver",
        fit_score=80,
        fit_reasons=["Python"],
    )
    a = analyze(job, resume, FakeClaude(ex))
    assert a.salary.max_cad == 170_000 and a.salary.source == "api"
    assert a.bucket == Bucket.TOP


def test_model_hourly_salary_converted(make_job, resume):
    ex = Extraction(
        salary_min=70,
        salary_max=80,
        salary_currency="CAD",
        salary_period="hour",
        work_mode=WorkMode.REMOTE,
        city=None,
        fit_score=75,
        fit_reasons=[],
    )
    a = analyze(make_job(location="Remote"), resume, FakeClaude(ex))
    assert a.salary.max_cad == 166_400 and a.bucket == Bucket.TOP and a.salary.source == "claude"


def test_claude_error_falls_back_to_rules(make_job, resume):
    class Failing:
        name = "claude"

        def extract(self, job, resume):
            raise RuntimeError("refusal")

    a = analyze(make_job(description="Remote. Salary: $160,000."), resume, Failing())
    assert a.salary.max_cad == 160_000 and a.work_mode == WorkMode.REMOTE


def test_digest_text(tmp_path, resume):
    state = run(deps(tmp_path, resume))
    text = format_digest(state["shown"])
    assert "Top matches" in text and "CAD" in text
