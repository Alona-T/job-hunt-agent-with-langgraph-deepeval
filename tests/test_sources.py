from job_hunt_agent.collector import collect, dedupe
from job_hunt_agent.config import SearchQuery
from job_hunt_agent.sources import MockSource, SourceError, adzuna, jsearch


def test_jsearch_parse():
    job = jsearch.parse(
        {
            "job_id": "abc",
            "job_title": "SDET",
            "employer_name": "Acme",
            "job_city": "Vancouver",
            "job_state": "BC",
            "job_country": "CA",
            "job_description": "Remote",
            "job_apply_link": "https://x",
            "job_min_salary": 140000,
            "job_max_salary": 160000,
            "job_salary_period": "YEAR",
            "job_is_remote": True,
        }
    )
    assert job.id == "jsearch:abc"
    assert job.location == "Vancouver, BC, CA"
    assert (job.salary_max, job.salary_period, job.remote_flag) == (160000, "year", True)


def test_adzuna_parse_marks_predicted_salary():
    job = adzuna.parse(
        {
            "id": "9",
            "title": "QA Lead",
            "company": {"display_name": "Acme"},
            "location": {"display_name": "Vancouver, British Columbia"},
            "salary_min": 90000,
            "salary_max": 90000,
            "salary_is_predicted": "1",
        }
    )
    assert job.id == "adzuna:9" and job.salary_is_estimate


def test_dedupe_keeps_richer_copy(make_job):
    short = make_job(id="a", description="x")
    rich = make_job(id="b", title="Senior QA Automation Engineer!", description="x" * 200)
    assert [j.id for j in dedupe([short, rich])] == ["b"]


def test_collect_survives_a_failing_source():
    class Broken:
        name = "broken"

        def fetch(self, query):
            raise SourceError("503")

    jobs, errors = collect([Broken(), MockSource()], SearchQuery())
    assert jobs and errors == ["broken: 503"]


def test_mock_has_a_duplicate_that_collapses():
    raw = MockSource().fetch(SearchQuery())
    assert len(dedupe(raw)) == len(raw) - 1
