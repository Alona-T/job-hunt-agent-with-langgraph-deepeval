# Job Hunt Agent

A small multi-agent pipeline that looks for jobs for me every day. It pulls new listings from job APIs, reads each one with Claude to find the salary and whether it is remote, scores how well it fits my resume, and sends the ones worth reading to Telegram, each with **Save** and **Not interested** buttons.

It runs fully offline too: with no API keys it uses sample listings and a rule-based analyst, so you can clone it and try it in a minute.

## What reaches me

The rules are in code ([`policy.py`](job_hunt_agent/policy.py)), not in a prompt, so the model can't relax them and the evals can check them.

| Rule | Setting |
| --- | --- |
| Role | Title matches a target role: QA, SDET, test automation, quality, AI / LLM / ML engineer |
| Work mode | Remote anywhere. Hybrid or onsite only in Greater Vancouver |
| Salary under CAD 130k | Hidden |
| CAD 130k-150k | "Maybe" |
| CAD 150k+ | "Top", sent first |
| No salary posted | "Salary not posted" bucket, sent last |
| Fit | At least 50/100 against the resume |

A range is judged by its top, because that's what you can negotiate toward. Hourly, monthly and USD salaries are converted to an annual CAD figure (2,080 hours a year, USD × 1.37). Adzuna's *predicted* salaries count as no salary, so a guess can't push a job into the top bucket. Thresholds are in [`config.py`](job_hunt_agent/config.py).

## How it works

```
             ┌──────────────┐    ┌───────────┐   Send per job   ┌─────────────┐    ┌──────┐    ┌──────────────┐
 START ────> │  Collector   │──> │ skip seen │ ───────────────> │   Analyst   │──> │ rank │──> │   Notifier   │──> END
             │ JSearch,     │    │ (SQLite)  │                  │ Claude, or  │    └──────┘    │ Telegram,    │
             │ Adzuna, mock │    └───────────┘                  │ rules       │                │ email, stdout│
             └──────────────┘                                   └─────────────┘                └──────────────┘
```

It's built with [LangGraph](https://langchain-ai.github.io/langgraph/) ([`graph.py`](job_hunt_agent/graph.py)):

1. **Collector** ([`collector.py`](job_hunt_agent/collector.py)) queries every source that has a key, then removes duplicates: the same posting often turns up on several boards. If one source fails, the others still run, and the error is reported at the end.
2. **Skip seen.** Jobs already analyzed in an earlier run are skipped, so each listing costs one Claude call, ever.
3. **Analyst** ([`analyst.py`](job_hunt_agent/analyst.py)) runs once per listing, in parallel, through LangGraph's `Send` API. It asks Claude (`claude-opus-5-5`) for a typed `Extraction` using [structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs): salary as written, currency, pay period, work mode, city, a 0-100 fit score and reasons. Claude reports facts, and code does the conversion and the keep / hide decision. A salary the API already gives in structured fields wins over anything read from the text. The resume sits in a cached system block, so after the first listing it's read from the prompt cache. If Claude errors, that listing falls back to the rule-based analyst.
4. **Rank** sorts top, then maybe, then no salary, and by fit within each bucket.
5. **Notifier** sends one Telegram message per job. `job-hunt bot` listens for button presses and records them in SQLite; `job-hunt saved` lists what you saved. An email digest is optional.

### Where the jobs come from

- **[JSearch](https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch)** on RapidAPI returns Google for Jobs results, which include postings from LinkedIn, Indeed and company career pages. The free tier is about 200 requests a month, and one run uses one request per search query (5 by default), so daily runs fit.
- **[Adzuna](https://developer.adzuna.com/)** Canada API, with free developer keys.

It doesn't scrape LinkedIn or Indeed directly, because their terms don't allow it.

## Evals

[`evals/labeled_jobs.jsonl`](evals/labeled_jobs.jsonl) holds 30 hand-labeled listings, each with the expected salary (annual CAD), work mode, bucket and whether I'd want to see it. They include the tricky cases: USD and hourly pay, "5+ years" that isn't a salary, "not a remote position", predicted salaries, `$150,000+`, a "Quality Control Technician" in a food plant that matches on title alone, and boundary salaries at exactly 130k and 150k.

```bash
python evals/run_evals.py            # rule-based analyst, offline, free
python evals/run_evals.py --claude   # Claude analyst, about 30 requests
```

| Metric | Rule-based analyst | Claude analyst |
| --- | --- | --- |
| Relevance precision | 0.947 | run `--claude` |
| Relevance recall | 1.000 | run `--claude` |
| Salary accuracy (within 2%) | 1.000 | run `--claude` |
| Work mode accuracy | 1.000 | run `--claude` |
| Bucket accuracy | 0.967 | run `--claude` |

The one rule-based miss is the food-plant quality technician: the title matches and keyword overlap can't tell the professions apart. Telling them apart is what the Claude fit score is for.

Two caveats. I wrote these 30 cases myself, and I fixed real gaps in the rules that they exposed (currency before the number, `$85/hour` with no "salary" keyword), so the rule-based scores flatter it. Listings from real runs that the pipeline got wrong are the best new cases to add. CI fails if the rule-based analyst drops below 0.90 precision, 0.95 recall or 0.95 salary accuracy.

## Setup

Python 3.12.

```bash
python3 -m venv venv
source venv/bin/activate
pip install -e ".[dev]"
```

Try it offline, with no keys:

```bash
job-hunt run --offline
```

For real runs, copy the example settings and fill in what you have. Every key is optional; anything missing falls back to mock data, the rule-based analyst or console output.

```bash
cp .env.example .env
```

| Variable | For |
| --- | --- |
| `ANTHROPIC_API_KEY` | Claude analyst ([console.anthropic.com](https://console.anthropic.com/)) |
| `RAPIDAPI_KEY` | JSearch |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | Adzuna |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Telegram digest. Create a bot with [@BotFather](https://t.me/BotFather), send it a message, then read your chat id from `https://api.telegram.org/bot<token>/getUpdates` |
| `SMTP_*`, `DIGEST_TO` | Optional email digest |

Put your resume in `data/resume.md` (git ignores it). Without it, the analyst scores against [`data/resume.example.md`](data/resume.example.md).

## Commands

```bash
job-hunt run              # collect, analyze, send to Telegram
job-hunt run --dry-run    # print the digest, send nothing, mark nothing as seen
job-hunt run --rules      # use the rule-based analyst even with a Claude key
job-hunt run --email      # also send the email digest
job-hunt bot              # record Save / Not interested presses
job-hunt saved            # list saved jobs
```

To get a digest every morning, schedule `job-hunt run` with cron or launchd, and keep `job-hunt bot` running so button presses are recorded.

## Tests

```bash
pytest -q
ruff check .
```

The tests cover salary parsing and conversion, work mode, the bucket edges, the location rule, source parsing, de-duplication, the whole graph on mock data (including the second run skipping seen jobs), notifier failure, and the Telegram button handler. Claude is replaced by a fake extractor, so the tests need no API key. CI runs lint, tests, the offline evals and an offline pipeline run on every push.

## Layout

```
job_hunt_agent/
  graph.py        LangGraph pipeline
  collector.py    collector agent + de-duplication
  analyst.py      analyst agent: Claude or rules
  rules.py        rule-based salary / work mode / fit
  policy.py       what is kept, hidden and how it is bucketed
  sources/        JSearch, Adzuna, mock
  notifiers/      Telegram, email, console
  bot.py          Telegram button listener
  store.py        SQLite: seen jobs and feedback
evals/            labeled listings + eval runner
tests/            unit tests
data/             mock listings, sample resume
```
