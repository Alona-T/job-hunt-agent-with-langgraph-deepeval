"""LinkedIn job alert emails, read from Gmail over IMAP.

LinkedIn has no job search API for individuals and its terms forbid scraping, so
this reads the alert emails LinkedIn sends you. It opens the mailbox read-only and
looks only at mail from the alert address. It never logs in to LinkedIn.

An alert holds the title, company, location and link, not the full post. When the
same job is also on a company board, the collector merges the two.
"""

from __future__ import annotations

import email
import email.policy
import imaplib
import re
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

from ..models import Job, WorkMode
from .base import SourceError

SENDER = "jobalerts-noreply@linkedin.com"
_LINK = re.compile(r"View job: https://www\.linkedin\.com/\S*?/jobs/view/(\d+)")
_MODE = re.compile(r"\((remote|hybrid|on-?site)\)", re.I)
_SUBJECT_PAY = re.compile(
    r"^\$(\d+(?:\.\d+)?)K?(?:\s*-\s*\$?(\d+(?:\.\d+)?)K)?\s*/\s*(year|hour): (.+?) at ", re.I
)


class LinkedInAlerts:
    name = "linkedin"

    def __init__(self, address: str, app_password: str, days: int = 14):
        self.address, self.app_password, self.days = address, app_password, days

    def fetch(self) -> list[Job]:
        since = (datetime.now(UTC) - timedelta(days=self.days)).strftime("%d-%b-%Y")
        jobs: dict[str, Job] = {}
        try:
            with imaplib.IMAP4_SSL("imap.gmail.com", timeout=30) as box:
                box.login(self.address, self.app_password.replace(" ", ""))
                box.select('"[Gmail]/All Mail"', readonly=True)
                _, found = box.search(None, f'(FROM "{SENDER}" SINCE {since})')
                for number in found[0].split():
                    _, parts = box.fetch(number, "(BODY.PEEK[])")
                    for job in parse_message(parts[0][1]):
                        jobs.setdefault(job.id, job)  # the first alert has the oldest date
        except (imaplib.IMAP4.error, OSError) as err:
            raise SourceError(f"could not read Gmail: {err}") from err
        return list(jobs.values())


def parse_message(raw: bytes) -> list[Job]:
    message = email.message_from_bytes(raw, policy=email.policy.default)
    body = message.get_body(preferencelist=("plain",))
    if body is None:
        return []
    sent = parsedate_to_datetime(message["date"]) if message["date"] else None
    return parse_alert(body.get_content(), sent, str(message["subject"] or ""))


def parse_alert(text: str, sent: datetime | None, subject: str = "") -> list[Job]:
    jobs = []
    pay = _SUBJECT_PAY.search(subject)
    for block in re.split(r"\n-{20,}\n", text.replace("\r\n", "\n")):
        link = _LINK.search(block)
        if not link:
            continue
        lines = [x.strip() for x in block[: link.start()].split("\n") if x.strip()]
        # The first block starts with a greeting; each job is title, company, location.
        start = next((i + 1 for i, x in enumerate(lines) if "based on your alert" in x), 0)
        lines = lines[start:]
        if len(lines) < 3:
            continue
        title, company, location = lines[:3]
        mode = _MODE.search(location)
        job = Job(
            id=f"linkedin:{link.group(1)}",
            source="LinkedIn alert",
            title=title,
            company=company,
            location=_MODE.sub("", location).strip(),
            url=f"https://www.linkedin.com/jobs/view/{link.group(1)}/",
            posted_at=sent,
            work_mode=WorkMode(mode.group(1).lower().replace("-", "")) if mode else None,
        )
        if pay and pay.group(4) == title:
            scale = 1000 if pay.group(3).lower() == "year" else 1
            job.salary_min = float(pay.group(1)) * scale
            job.salary_max = float(pay.group(2) or pay.group(1)) * scale
            job.salary_period = pay.group(3).lower()
        jobs.append(job)
    return jobs
