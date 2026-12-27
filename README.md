# Job Hunt Agent

An agent that looks for jobs for you. It scans job boards and your LinkedIn alert emails, keeps the jobs that pass your filters, and asks you about each one on Telegram. Say **Yes** and it tailors your CV to that job, sends you the PDF and adds a row to your spreadsheet. Say **No** and the job goes to a Rejected tab.

It never applies to a job or contacts an employer. You do that.

Built with [LangGraph](https://langchain-ai.github.io/langgraph/) and tested with [DeepEval](https://deepeval.com/). Works with Claude, OpenAI, Gemini or a local model.

## Try it in two minutes

You need Python 3.12 or newer. The demo uses made-up jobs and a made-up CV, so it needs no keys.

```bash
git clone https://github.com/Alona-T/job-hunt-agent-with-langgraph-deepeval.git
cd job-hunt-agent-with-langgraph-deepeval
python3 -m venv venv
source venv/bin/activate
pip install -e ".[dev]"
job-hunt demo
```

It shows three matches out of eight jobs. Answer `y` to one, then open the PDF and the spreadsheet it made in `output/demo`.

## Use it for your own search

**1. Say what you want.** Copy the example settings and edit the copy.

```bash
cp -n settings.example.toml settings.toml
```

Every filter is a setting in your `settings.toml`, and the code holds no personal values. Git ignores `settings.toml`, so your choices stay on your computer. The example is a QA engineer in Vancouver:

| Filter | Setting | Example value |
| --- | --- | --- |
| Titles | `[titles] include`, `exclude` | Senior SDET, QA Lead, QA Manager, Senior Software QA Engineer, Senior AI QA Engineer |
| Remote | `[location] remote_countries` | `["CA", "US"]`: remote jobs open to people in Canada or the US. Use `["CA"]` if you can only work in Canada, or `[]` to skip remote jobs |
| Hybrid / onsite | `[location] cities`, `region` | Cities in Greater Vancouver, in BC |
| Salary | `[salary] minimum`, `currency`, `exchange_rates` | At least 130,000 CAD a year. Other currencies and hourly pay are converted |
| Posted | `[posted] max_age_days`, `reposted_max_age_days` | In the last 60 days, or reposted in the last 30 |
| Job boards | `[sources]` | Company boards on Greenhouse, Lever and Ashby, plus Himalayas and We Work Remotely |
| Scan schedule | `[bot] scan_every_hours` | Every 12 hours |

A typo or unknown setting stops the app with a message that names it. Run `job-hunt check` to see which settings it loaded. If a remote job is listed in a country not on your list, but its text says it also hires in yours, you see it as unverified with that sentence quoted, so you can decide.

A salary range is compared by its top, so 110-150k passes a 130k minimum. Set `compare = "bottom"` to be stricter. Jobs with no salary are shown as "Not posted"; set `show_if_not_posted = false` to drop them.

Run every command below from the project folder, with the virtual environment turned on. A new Terminal window starts without it, and then you get `command not found: job-hunt`. Turn it on again with:

```bash
cd job-hunt-agent-with-langgraph-deepeval
source venv/bin/activate
```

**2. Add your CV.** Keep the headings and replace the text. Git ignores this file.

```bash
cp -n data/master_cv.example.md data/master_cv.md
```

**3. Pick a model and add keys.**

```bash
cp -n .env.example .env
```

| `MODEL` in `.env` | Key | Extra install |
| --- | --- | --- |
| `anthropic:claude-opus-5-5` | `ANTHROPIC_API_KEY` | none |
| `openai:<model>` | `OPENAI_API_KEY` | `pip install -e ".[openai]"` |
| `google_genai:<model>` | `GOOGLE_API_KEY` | `pip install -e ".[google]"` |
| `ollama:<model>` | none, runs on your computer | `pip install -e ".[ollama]"` |

These are API keys, billed separately from a ChatGPT or Claude subscription. With `MODEL` empty, simple rules read the posts, and tailoring only reorders your CV without rewording it.

**4. Set up Telegram.** Message [@BotFather](https://t.me/BotFather), send `/newbot`, and put the token in `.env`. Then get your chat id. Run this, open the link it shows, and send your bot any message. It prints a `TELEGRAM_CHAT_ID=...` line to add to `.env`:

```bash
job-hunt setup-telegram
```

**5. Optional: skip jobs you already have.** If you tracked jobs somewhere else, export that sheet as CSV and save it as `data/seen_jobs.csv`. It needs a company column and a title column (`Company`, `Title` or `Role`); a link column (`Link`, `URL` or `Posting`) helps. Other columns are ignored. A job matches by its link, or by company and title, so "Sr. SDET" at "Acme Inc." matches "Senior SDET" at "Acme". The bot never sends these. Git ignores the file.

```csv
Company,Title,Link
Acme,Senior SDET,https://jobs.lever.co/acme/123
Example Co,QA Manager,
```

**6. Optional: open your tracker on your phone.** Set `[files] folder` in `settings.toml` to a synced folder, such as iCloud Drive (`"~/Library/Mobile Documents/com~apple~CloudDocs/job-hunt"`) or a Google Drive folder. The tracker and a `cvs` folder go there. The agent's own memory (`output/jobs.sqlite3`) stays in the project.

**7. Start it.**

```bash
job-hunt check    # shows what is set up and tests the model
job-hunt bot      # scans every 12 hours while it runs; send /scan to scan now
```

The bot sends up to 10 matches at a time, newest first.

No Telegram? `job-hunt scan` does the same in the terminal.

## Where the jobs come from

| Source | Setup |
| --- | --- |
| Greenhouse, Lever, Ashby | None. Edit the list of companies in `settings.toml` |
| Himalayas, We Work Remotely | None |
| LinkedIn job alert emails | A Gmail address and [app password](https://support.google.com/accounts/answer/185833) in `.env` |
| JSearch (Google for Jobs), Adzuna | Optional API keys |

It does not scrape LinkedIn, Indeed or Glassdoor, because their terms forbid it. It reads the alert emails LinkedIn sends you instead. An app password opens the whole mailbox, so a separate Gmail account that only receives alerts is safer. The agent opens it read-only and looks only at mail from LinkedIn's alert address.

An alert has no job text and often no work mode, so many LinkedIn jobs land in "check yourself". If you say yes to one, the bot asks you to paste the post. The email's date counts as the posting date.

A repost is the same job (company, title and city) listed again with a newer date, on the same board or another one. An edit to an old post does not count, because boards change that date for any small fix.

## How it works

```mermaid
flowchart LR
    subgraph Scan
        A[collect] --> B[screen<br/>title and date] --> C[read<br/>one per job, in parallel] --> D[select]
    end
    subgraph One per job
        E{ask you} -- no --> F[Rejected tab]
        E -- yes --> G[tailor CV] --> H[check]
        H -- problem, once --> G
        H --> I[PDF] --> J[Applied tab]
    end
    D --> E
```

- **The model reads, code decides.** The model reports facts such as salary and work mode. [`filters.py`](job_hunt_agent/filters.py) compares them with your settings, so a prompt or a job post cannot bend your rules.
- **Three outcomes, not two.** If a fact is missing, or the board says "remote" and the text mentions office days, the job is *unverified*. You see it in a separate list with the reason.
- **It waits for you.** Each job is its own LangGraph run, paused with `interrupt()` and saved in SQLite. You can answer a week later, or after a restart.
- **The CV stays true.** The model may only pick, order and reword your bullets and write the summary. Code copies employers, dates, education and every skill. A reworded line with a new number, name or tool is sent back once, and then replaced by your own wording. The PDF is at most two pages. Edit [`cv.typ`](job_hunt_agent/cv.typ) to change its look.
- **The spreadsheet is yours.** `output/job_tracker.xlsx` has an Applied tab (date, outcome, position, company, salary, feedback on CV, interviews, offer) and a Rejected tab (date, position, company, salary). Outcome is a dropdown you fill in, from "No response" and "CV rejected" through HR, tech and final rounds (each "in progress" or "rejected") to the offer, plus "Withdrawn by you" and "Closed". The agent only adds rows and never edits one. A tracker made by an older version gets these columns, in this order, the next time a row is added. Your values, links and own columns stay.

## Evals

```bash
pytest evals                 # exact checks, free, also run on every push
pytest evals --with-model    # adds the checks that call your model
```

**Zero tolerance.** One leak fails the run. A job must never be selected when it is:

1. below the minimum salary
2. outside your locations, such as onsite in Toronto
3. older than your limit, and not reposted recently

| Checked with | What it covers |
| --- | --- |
| 50 labeled jobs | Traps such as a bonus that lifts the total over the minimum, "remote-friendly" jobs in a Toronto office, Vancouver in Washington State, an old post that says it was updated today, and good jobs that must get through |
| A fooled model | The same jobs with a model that calls everything a perfect match. The rules must still hold |
| Salary sweep | 57 amounts from 60k to 200k in 9 ways of writing them, by hour, month and year, in CAD and USD |
| Other cities | 14 cities in 7 ways of describing office work |
| CV claims | Added tools, employers, results and inflated numbers must be removed |
| Your model, with `--with-model` | The same zero-tolerance checks on its reading, tailoring quality scored by a judge model, and job posts that try to give the model orders |

The exact checks pass. **I have not run the `--with-model` checks yet**, so there are no scores for any model here.

I wrote the labeled jobs myself and fixed the rules where they failed, so a pass shows these mistakes are covered, not that every post on the internet is read correctly. When a wrong job reaches you, add it to [`filter_cases.jsonl`](evals/filter_cases.jsonl).

## Limits

- The bot runs only while your computer is on and `job-hunt bot` is open.
- Company boards have no shared search, so it checks only the companies on your list.
- The invented-claims check catches numbers, names and tools. It cannot catch every overstatement, so read the CV before you send it.

## Tests

```bash
pytest
ruff check .
```

Models, Telegram and Gmail are replaced with fakes, so the tests need no keys.
