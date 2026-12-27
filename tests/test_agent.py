"""The two graphs, the tracker and the bot, with sample jobs and a fake model."""

from datetime import date

import pytest
import requests
from conftest import FakeModel
from openpyxl import load_workbook

from job_hunt_agent.agent import Agent, summary
from job_hunt_agent.bot import Bot, Telegram, TelegramError
from job_hunt_agent.config import ConfigError, Secrets, load_preferences
from job_hunt_agent.graph import ApplicationDeps, Applications
from job_hunt_agent.llm import load_model
from job_hunt_agent.models import Facts, TailoredCV, Verdict
from job_hunt_agent.sources.sample import SampleJobs
from job_hunt_agent.tracker import Tracker

GOOD = TailoredCV(
    summary="Lead QA Engineer with 10+ years of experience.",
    skill_order=["s2"],
    bullets=[{"id": "r1b2", "text": "Built a Playwright framework with 900 tests."}],
    feedback="Strong Playwright match. No Kubernetes in the CV.",
)
INVENTED = TailoredCV(
    **GOOD.model_dump(exclude={"bullets"}),
    bullets=[{"id": "r1b2", "text": "Built a Kubernetes platform with 5,000 tests."}],
)


def rows(path, tab):
    """Each row as {column name: value}."""
    sheet = load_workbook(path)[tab]
    header = [c.value for c in sheet[1]]
    return [
        dict(zip(header, r, strict=True))
        for r in sheet.iter_rows(min_row=2, values_only=True)
        if any(r)
    ]


def test_scan_sorts_the_sample_jobs(agent):
    state = agent.scan()
    assert [d.job.id for d in state["selected"]] == ["sample:3", "sample:1", "sample:2"]
    assert [d.job.id for d in state["unverified"]] == ["sample:7"]
    reasons = {d.job.id: d.reason for d in state["decisions"] if d.verdict is Verdict.REJECTED}
    assert "Toronto" in reasons["sample:4"]
    assert "below your minimum" in reasons["sample:5"]
    assert "95 days" in reasons["sample:6"]
    assert "title" in reasons["sample:8"]


def test_shown_jobs_are_not_shown_again(agent):
    for decision in agent.scan()["selected"]:
        agent.store.mark_shown(decision)
    assert agent.scan()["selected"] == []


def test_model_reads_each_post_once_and_failures_are_retried(prefs, paths):
    facts = Facts(
        salary_min=None, salary_max=None, salary_currency=None, salary_period=None,
        work_mode="unknown", remote_countries=[],
    )  # fmt: skip
    model = FakeModel(RuntimeError("no credit"))
    agent = Agent(prefs, paths, [SampleJobs()], model, "fake")
    state = agent.scan()
    assert state["selected"] == [] and "RuntimeError" in summary(state)
    model.answers = [facts]
    calls = len(model.prompts)
    agent.scan()
    after = len(model.prompts)
    assert after > calls
    agent.scan()
    assert len(model.prompts) == after  # read from the cache


def start(agent):
    decision = agent.scan()["selected"][1]
    agent.open(decision)
    return decision.job.short_id


def test_yes_makes_a_cv_and_one_applied_row(agent, paths):
    short_id = start(agent)
    assert agent.applications.waiting_for(short_id) == "yes_or_no"
    assert not (paths.output / "cvs").exists()  # nothing happens before the yes
    assert not paths.tracker.exists()
    state = agent.applications.answer(short_id, "yes")
    assert state["status"] == "applied"
    assert (paths.output / "cvs").joinpath(state["pdf_path"]).read_bytes().startswith(b"%PDF")
    [row] = rows(paths.tracker, "Applied")
    assert row["Date"].date() == date.today()
    assert (row["Position"], row["Company"], row["Salary"]) == (
        "Senior SDET",
        "Cedar Cloud",
        "145,000-170,000 CAD/year",
    )
    assert row["Outcome"] is None
    assert rows(paths.tracker, "Rejected") == []
    assert agent.applications.waiting_for(short_id) is None


def test_no_adds_one_rejected_row_and_no_cv(agent, paths):
    agent.applications.answer(start(agent), "no")
    assert len(rows(paths.tracker, "Rejected")) == 1
    assert rows(paths.tracker, "Applied") == []
    assert not (paths.output / "cvs").exists()


def test_the_question_survives_a_restart(agent, paths):
    short_id = start(agent)
    later = Applications(deps_of(agent), paths.database)  # a new process, same file
    assert later.waiting_for(short_id) == "yes_or_no"
    assert later.answer(short_id, "yes")["status"] == "applied"


def deps_of(agent):
    return ApplicationDeps(agent.paths.cv, agent.paths.cvs, Tracker(agent.paths.tracker))


def with_model(prefs, paths, *answers):
    agent = Agent(prefs, paths, [SampleJobs()])
    model = FakeModel(*answers)
    deps = deps_of(agent)
    deps.model = model
    agent.applications = Applications(deps, paths.database)
    return agent, model


def test_an_invented_line_is_sent_back_once_and_fixed(prefs, paths):
    agent, model = with_model(prefs, paths, INVENTED, GOOD)
    state = agent.applications.answer(start(agent), "yes")
    assert "number 5000" in model.prompts[1][1][1]  # the second try names the problem
    assert state["restored"] == 0
    assert state["tailored"]["bullets"][0]["text"] == GOOD.bullets[0].text


def test_a_line_that_stays_invented_goes_back_to_the_original(prefs, paths):
    agent, model = with_model(prefs, paths, INVENTED)
    state = agent.applications.answer(start(agent), "yes")
    assert len(model.prompts) == 2
    assert state["restored"] == 1
    assert "TypeScript framework with 900 tests" in state["tailored"]["bullets"][0]["text"]


def test_tracker_keeps_what_you_typed(agent, paths):
    job = agent.scan()["selected"][0].job
    tracker = Tracker(paths.tracker)
    assert tracker.add_applied(job, "x", "y")
    book = load_workbook(paths.tracker)
    book["Applied"]["G2"] = "Phone screen on Friday"
    book["Applied"]["B2"] = "HR screen: in progress"
    book.save(paths.tracker)
    other = job.model_copy(update={"id": "other", "title": "=HYPERLINK(1)"})
    assert tracker.add_applied(other, "x", "y")
    assert not tracker.add_applied(job, "x", "y")
    sheet = load_workbook(paths.tracker)["Applied"]
    assert sheet["G2"].value == "Phone screen on Friday"
    assert sheet["B2"].value == "HR screen: in progress"
    assert (sheet["C3"].value, sheet["C3"].data_type) == ("=HYPERLINK(1)", "s")


class FakeTelegram(Telegram):
    def __init__(self):
        super().__init__("token", "42")
        self.calls = []

    def call(self, method, files=None, **data):
        self.calls.append((method, data))
        return []

    @property
    def texts(self):
        return [d.get("text") or d.get("caption") for m, d in self.calls if m.startswith("send")]


def press(bot, data, chat=42):
    message = {"chat": {"id": chat}, "message_id": 7}
    bot.handle({"callback_query": {"id": "1", "data": data, "message": message}})


def test_bot_yes_no_and_double_press(agent, paths):
    telegram = FakeTelegram()
    bot = Bot(agent, telegram)
    bot.scan()
    buttons = [
        b["callback_data"]
        for m, d in telegram.calls
        if "reply_markup" in d
        for row in d["reply_markup"]["inline_keyboard"]
        for b in row
    ]
    assert len([b for b in buttons if b.startswith("yes:")]) == 3
    assert len([b for b in buttons if b.startswith("open:")]) == 1
    first, second, _ = [b for b in buttons if b.startswith("yes:")]
    press(bot, first, chat=666)  # a stranger
    assert not paths.tracker.exists()
    press(bot, first)
    press(bot, first)
    press(bot, second.replace("yes:", "no:"))
    assert len(rows(paths.tracker, "Applied")) == 1
    assert len(rows(paths.tracker, "Rejected")) == 1
    assert "sendDocument" in [m for m, _ in telegram.calls]
    assert any("Already answered" in t for t in telegram.texts)


def test_bot_sends_a_long_list_in_parts(agent, monkeypatch):
    monkeypatch.setattr("job_hunt_agent.bot.MAX_CARDS", 2)
    telegram = FakeTelegram()
    bot = Bot(agent, telegram)
    bot.scan()
    assert "Send /scan for the next ones" in " ".join(telegram.texts)
    telegram.calls.clear()
    bot.scan()
    assert len([t for t in telegram.texts if "Salary:" in t]) == 1


def test_bot_waits_when_excel_has_the_file_open(agent, paths):
    telegram = FakeTelegram()
    bot = Bot(agent, telegram)
    bot.scan()
    short_id = next(j.short_id for j in SampleJobs().fetch() if j.id == "sample:1")
    lock = paths.output / "~$job_tracker.xlsx"
    lock.touch()
    press(bot, f"yes:{short_id}")
    assert "Close it and try again" in telegram.texts[-1]
    lock.unlink()
    press(bot, f"retry:{short_id}")
    assert len(rows(paths.tracker, "Applied")) == 1


def test_bot_asks_for_the_text_of_a_linkedin_job(agent, paths):
    telegram = FakeTelegram()
    bot = Bot(agent, telegram)
    decision = agent.scan()["selected"][0]
    text = decision.job.description
    decision.job.description = ""
    agent.store.mark_shown(decision)
    bot.send_card(decision)
    short_id = decision.job.short_id
    press(bot, f"yes:{short_id}")
    assert "copy it and send it here" in telegram.texts[-1]
    assert not paths.tracker.exists()
    for part in (text[:100], text[100:]):
        bot.handle({"message": {"chat": {"id": 42}, "text": part}})
    press(bot, f"post:{short_id}")
    assert len(rows(paths.tracker, "Applied")) == 1


def test_telegram_errors_hide_the_token(monkeypatch):
    def fail(url, **kwargs):
        raise requests.ConnectionError(url)

    monkeypatch.setattr(requests, "post", fail)
    with pytest.raises(TelegramError) as error:
        Telegram("SECRET").call("getMe")
    assert "SECRET" not in str(error.value)
    assert "SECRET" not in repr(Secrets(telegram_bot_token="SECRET"))


def test_helpful_setup_errors(tmp_path, monkeypatch):
    bad = tmp_path / "settings.toml"
    bad.write_text("[titles]\ninclud = []\n")
    with pytest.raises(ConfigError, match="titles.includ"):
        load_preferences(bad)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ConfigError, match="OPENAI_API_KEY"):
        load_model("openai:some-model")
    with pytest.raises(ConfigError, match="provider:model"):
        load_model("some-model")


def test_jobs_in_the_skip_list_are_not_sent(prefs, paths, tmp_path):
    from job_hunt_agent.config import Paths
    from job_hunt_agent.seen import SeenJobs

    jobs = SampleJobs().fetch()
    first = Agent(prefs, paths, [SampleJobs()]).scan()["selected"]
    assert first, "the sample needs matches for this test"
    known = first[0].job
    other = first[1].job if len(first) > 1 else None
    skip = tmp_path / "seen_jobs.csv"
    # Exported from another tracker: different column names, "Sr." spelling, link only.
    skip.write_text(
        "Found,Company,Role,Posting\n"
        f"2026-12-01,{known.company} Inc.,{known.title.replace('Senior', 'Sr.')},\n"
        + (f"2026-12-02,Somebody else,Other job,{other.url}/\n" if other else ""),
        encoding="utf-8",
    )
    fresh = Paths(paths.cv, tmp_path / "out", skip)
    state = Agent(prefs, fresh, [SampleJobs()]).scan()
    sent = {d.job.short_id for d in state["selected"] + state["unverified"]}
    assert known.short_id not in sent
    if other:
        assert other.short_id not in sent
    assert state["already_seen"] == (2 if other else 1)
    assert "Skipped" in summary(state)
    assert len(SeenJobs.from_csv(skip)) == (2 if other else 1)
    assert len(jobs) > len(sent)


def test_skip_list_links_keep_the_job_part_of_the_address():
    from job_hunt_agent.models import Job
    from job_hunt_agent.seen import SeenJobs

    seen = SeenJobs([{"Link": "https://www.indeed.com/viewjob?jk=abc&utm_source=x"}])

    def job(url):
        return Job(id=url, source="t", title="QA Lead", company="X", location="", url=url)

    assert job("https://indeed.com/viewjob?jk=abc") in seen
    assert job("https://www.indeed.com/viewjob?jk=other") not in seen


def test_tracker_and_cvs_go_to_your_folder(prefs, paths, tmp_path):
    from job_hunt_agent.config import Paths

    synced = tmp_path / "iCloud" / "job-hunt"
    synced.parent.mkdir()
    mine = Paths(paths.cv, tmp_path / "out", None, synced)
    agent = Agent(prefs, mine, [SampleJobs()])
    decision = agent.scan()["selected"][0]
    agent.open(decision)
    state = agent.applications.answer(decision.job.short_id, "yes")
    assert state["pdf_path"].startswith(str(synced / "cvs"))
    assert (synced / "job_tracker.xlsx").exists()
    assert (tmp_path / "out" / "jobs.sqlite3").exists()  # the agent's memory stays local
    assert not (tmp_path / "out" / "job_tracker.xlsx").exists()


def test_files_folder_must_be_somewhere_real():
    from job_hunt_agent.config import ConfigError, Paths

    try:
        Paths.real("/no/such/place/job-hunt")
    except ConfigError as err:
        assert "does not exist" in str(err)
    else:
        raise AssertionError("expected a ConfigError")


def test_outcome_is_second_with_a_typed_dropdown(paths):
    from job_hunt_agent.models import Job
    from job_hunt_agent.tracker import OUTCOMES

    tracker = Tracker(paths.tracker)
    assert tracker.add_applied(
        Job(id="a", source="t", title="QA Lead", company="A", url=""), "x", "y"
    )
    sheet = load_workbook(paths.tracker)["Applied"]
    assert [c.value for c in sheet[1]][:3] == ["Date", "Outcome", "Position"]
    [rule] = sheet.data_validations.dataValidation
    # Typed into the rule, so Numbers and Google Sheets show it too. Excel allows 255.
    assert rule.formula1 == '"' + ",".join(OUTCOMES) + '"'
    assert len(rule.formula1) - 2 <= 255
    assert str(rule.sqref) == "B2:B1000"


def test_an_older_tracker_is_reordered_and_keeps_everything(paths):
    from openpyxl import Workbook
    from openpyxl.worksheet.datavalidation import DataValidation

    from job_hunt_agent.models import Job

    # The layout from the day before: Outcome near the end, choices on a hidden tab.
    old = Workbook()
    old.remove(old.active)
    applied = old.create_sheet("Applied")
    applied.append(
        ["Date", "Position", "Company", "Salary", "Feedback on CV", "Interviews", "Offer",
         "Outcome", "Job ID", "My notes"]
    )  # fmt: skip
    applied.append([date(2026, 12, 1), "QA Lead", "A", "x", "y", "HR call", None,
                    "Offer: declined by you", "a", "call back"])  # fmt: skip
    applied["B2"].hyperlink = "https://a.example/job"
    rule = DataValidation(type="list", formula1="Lists!$A$1:$A$14")
    rule.add("H2:H1000")
    applied.add_data_validation(rule)
    old.create_sheet("Rejected").append(["Date", "Position", "Company", "Salary", "Job ID"])
    old.create_sheet("Lists").append(["No response"])
    paths.tracker.parent.mkdir(parents=True, exist_ok=True)
    old.save(paths.tracker)

    tracker = Tracker(paths.tracker)
    assert not tracker.add_applied(
        Job(id="a", source="t", title="QA Lead", company="A", url=""), "x", "y"
    )
    book = load_workbook(paths.tracker)
    assert "Lists" not in book.sheetnames
    sheet = book["Applied"]
    [row] = rows(paths.tracker, "Applied")
    assert [c.value for c in sheet[1]][:2] == ["Date", "Outcome"]
    assert [c.value for c in sheet[1]][-1] == "My notes"  # your own column stays
    assert row["Outcome"] == "Offer: declined"  # renamed to today's choice
    assert (row["Interviews"], row["My notes"], row["Job ID"]) == ("HR call", "call back", "a")
    assert sheet["C2"].hyperlink.target == "https://a.example/job"
    assert str(sheet.data_validations.dataValidation[0].sqref) == "B2:B1000"
