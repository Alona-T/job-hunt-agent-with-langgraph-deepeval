"""The analyst agent: read each listing, extract salary and work mode, score fit.

Two interchangeable extractors:

- RuleExtractor runs offline with no API key.
- ClaudeExtractor asks Claude for a structured Extraction per listing.

Either way the keep / hide decision is made by policy.decide(), in code.
"""

from __future__ import annotations

import logging
from typing import Protocol

import anthropic

from . import config, rules
from .models import Analysis, Extraction, Job, Salary, WorkMode
from .policy import decide

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You read job postings for one candidate and report facts about each posting.

Report salary exactly as the posting states it: the numbers, currency and pay \
period. Do not estimate or convert, and use null when the posting gives no salary. \
A salary for a different role, or years of experience, is not a salary.

Work mode is what the posting says about where the work happens. "Remote in Canada" \
is remote. Any required office days make it hybrid. Use unknown when the posting \
does not say.

Score fit from 0 to 100 by comparing the posting's must-have requirements with the \
candidate's resume. 80+ means the candidate meets nearly every requirement; 50 means \
about half; under 30 means a different profession. Seniority counts: a lead or senior \
candidate is a weak fit for a junior role. Give two or three short reasons."""


class Extractor(Protocol):
    name: str

    def extract(self, job: Job, resume: str) -> Extraction: ...


class RuleExtractor:
    name = "rules"

    def extract(self, job: Job, resume: str) -> Extraction:
        salary = rules.salary_from_text(f"{job.title}\n{job.description}")
        fit, reasons = rules.keyword_fit(job, resume)
        return Extraction(
            salary_min=salary.min_cad,
            salary_max=salary.max_cad,
            salary_currency="CAD" if salary.min_cad else None,
            salary_period="year" if salary.min_cad else None,
            work_mode=rules.extract_work_mode(job),
            city=None,
            fit_score=fit,
            fit_reasons=reasons,
        )


class ClaudeExtractor:
    """One structured-output request per listing.

    The resume goes in a cached system block, so every listing after the first
    reads it from the prompt cache.
    """

    name = "claude"

    def __init__(self, client: anthropic.Anthropic | None = None, model: str = config.MODEL):
        self.client = client or anthropic.Anthropic()
        self.model = model

    def extract(self, job: Job, resume: str) -> Extraction:
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=4000,
            # Low effort: this is extraction and scoring, not open-ended reasoning.
            output_config={"effort": "low"},
            # If a safety classifier declines, the API retries on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=[
                {"type": "text", "text": SYSTEM_PROMPT},
                {
                    "type": "text",
                    "text": f"<resume>\n{resume}\n</resume>",
                    "cache_control": {"type": "ephemeral"},
                },
            ],
            messages=[{"role": "user", "content": _format_job(job)}],
            output_format=Extraction,
        )
        if response.stop_reason == "refusal" or response.parsed_output is None:
            raise RuntimeError(
                f"Claude returned no extraction (stop_reason={response.stop_reason})"
            )
        return response.parsed_output


def _format_job(job: Job) -> str:
    return (
        f"<posting>\nTitle: {job.title}\nCompany: {job.company}\n"
        f"Location: {job.location or 'not given'}\n\n{job.description}\n</posting>"
    )


def default_extractor(settings: config.Settings | None = None) -> Extractor:
    settings = settings or config.Settings()
    return ClaudeExtractor() if settings.has_llm else RuleExtractor()


def analyze(job: Job, resume: str, extractor: Extractor) -> Analysis:
    try:
        ex = extractor.extract(job, resume)
    except (anthropic.APIError, RuntimeError) as err:
        log.warning("Claude failed on %s (%s); using rules for this listing", job.id, err)
        ex = RuleExtractor().extract(job, resume)

    # A structured salary from the API wins over anything read from the text.
    salary = rules.salary_from_api(job)
    if salary is None:
        salary = Salary(
            min_cad=rules.to_annual_cad(ex.salary_min, ex.salary_currency, ex.salary_period),
            max_cad=rules.to_annual_cad(ex.salary_max, ex.salary_currency, ex.salary_period),
            source="none" if ex.salary_min is None and ex.salary_max is None else extractor.name,
        )

    work_mode = WorkMode.REMOTE if job.remote_flag else ex.work_mode
    location = " ".join(filter(None, [job.location, ex.city]))
    bucket, why = decide(job.title, salary, work_mode, location, ex.fit_score)
    return Analysis(
        job=job,
        salary=salary,
        work_mode=work_mode,
        fit_score=ex.fit_score,
        fit_reasons=ex.fit_reasons,
        bucket=bucket,
        hidden_reason=why,
    )
