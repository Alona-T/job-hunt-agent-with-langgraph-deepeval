"""The Telegram bot. Scans on a schedule, asks Yes or No for each job, sends the CV back.

It uses long polling, so it runs on your own computer with no public address.
It answers only your chat, and it never applies to a job or contacts an employer.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

import requests

from .agent import Agent, describe, summary
from .config import ConfigError
from .models import Decision
from .tracker import TrackerBusy

log = logging.getLogger(__name__)
HELP = (
    "I look for jobs that match your settings and ask you about each one.\n"
    "Yes: I tailor your CV, send you the PDF and add the job to the Applied tab.\n"
    "No: the job goes to the Rejected tab.\n"
    "You send the application yourself.\n\n/scan looks for new jobs now."
)
# The first scan can find dozens. The rest stay unseen and come with the next scans.
MAX_CARDS = 10
MAX_UNVERIFIED = 10


class TelegramError(RuntimeError):
    pass


class Telegram:
    def __init__(self, token: str, chat_id: str = ""):
        self._url = f"https://api.telegram.org/bot{token}/"
        self.chat_id = chat_id

    def call(self, method: str, files: dict | None = None, **data) -> dict | list:
        try:
            if files:
                response = requests.post(self._url + method, data=data, files=files, timeout=60)
            else:
                response = requests.post(self._url + method, json=data, timeout=60)
            reply = response.json()
        except (requests.RequestException, ValueError) as err:
            # `from None`: the original error text holds the URL, and the URL holds the token.
            raise TelegramError(f"{method}: {type(err).__name__}") from None
        if not reply.get("ok"):
            raise TelegramError(f"{method}: {reply.get('description')}")
        return reply["result"]

    def send(self, text: str, buttons: list[list[tuple[str, str]]] | None = None) -> None:
        # No parse_mode, so text from a job post cannot add links or formatting.
        extra = {"reply_markup": _keyboard(buttons)} if buttons else {}
        self.call(
            "sendMessage",
            chat_id=self.chat_id,
            text=text[:4000],
            link_preview_options={"is_disabled": True},
            **extra,
        )

    def send_file(self, path: Path, caption: str) -> None:
        with path.open("rb") as file:
            self.call(
                "sendDocument",
                files={"document": (path.name, file)},
                chat_id=self.chat_id,
                caption=caption[:1000],
            )


def _keyboard(buttons: list[list[tuple[str, str]]]) -> dict:
    rows = [[{"text": text, "callback_data": data} for text, data in row] for row in buttons]
    return {"inline_keyboard": rows}


class Bot:
    def __init__(self, agent: Agent, telegram: Telegram):
        self.agent = agent
        self.telegram = telegram
        self.store = agent.store

    # --- Scanning -----------------------------------------------------------------

    def scan(self, quiet: bool = False) -> None:
        """`quiet` skips the "nothing new" message on scheduled scans."""
        state = self.agent.scan()
        self.store.set_note("last_scan", str(time.time()))
        found = state["selected"] or state["unverified"] or state.get("errors")
        if found or not quiet:
            self.telegram.send(summary(state))
        for decision in state["selected"][:MAX_CARDS]:
            self.send_card(decision)
            self.store.mark_shown(decision)
        if len(state["selected"]) > MAX_CARDS:
            self.telegram.send(f"These are the {MAX_CARDS} newest. Send /scan for the next ones.")
        self.send_unverified(state["unverified"][:MAX_UNVERIFIED])

    def send_card(self, decision: Decision) -> None:
        self.agent.open(decision)
        short_id = decision.job.short_id
        buttons = [[("✅ Yes, tailor my CV", f"yes:{short_id}"), ("❌ No", f"no:{short_id}")]]
        self.telegram.send(describe(decision), buttons)

    def send_unverified(self, decisions: list[Decision]) -> None:
        """Never mixed with the matches: something we need to know is missing."""
        if not decisions:
            return
        lines = ["These might fit, but I could not confirm everything:"]
        buttons = []
        for number, decision in enumerate(decisions, 1):
            job = decision.job
            lines.append(f"\n{number}. {job.title}, {job.company}\n{decision.reason}\n{job.url}")
            buttons.append((str(number), f"open:{job.short_id}"))
            self.store.mark_shown(decision)
        lines.append("\nPress a number to say yes or no to that job.")
        rows = [buttons[i : i + 5] for i in range(0, len(buttons), 5)]
        self.telegram.send("\n".join(lines), rows)

    def scan_if_due(self) -> None:
        last = float(self.store.note("last_scan") or 0)
        if time.time() - last < self.agent.scan_deps.prefs.bot.scan_every_hours * 3600:
            return
        # Count a failed scan too, or it would repeat every minute.
        self.store.set_note("last_scan", str(time.time()))
        self.scan(quiet=True)

    # --- Your messages and buttons ----------------------------------------------------

    def handle(self, update: dict) -> None:
        if press := update.get("callback_query"):
            if str(press.get("message", {}).get("chat", {}).get("id")) == self.telegram.chat_id:
                self.telegram.call("answerCallbackQuery", callback_query_id=press["id"])
                self.on_button(press.get("data") or "", press["message"]["message_id"])
        elif message := update.get("message"):
            if str(message.get("chat", {}).get("id")) == self.telegram.chat_id:
                self.on_text(message.get("text") or "")

    def on_text(self, text: str) -> None:
        if text == "/scan":
            self.telegram.send("Scanning. This takes a minute or two.")
            self.scan()
        elif (short_id := self.store.note("wants_post")) and not text.startswith("/"):
            # Telegram splits long texts into several messages, so collect until "Done".
            post = "\n".join(filter(None, [self.store.note("post"), text]))
            self.store.set_note("post", post)
            self.telegram.send(
                f"Got {len(post):,} characters. Send more, or press Done.",
                [[("Done", f"post:{short_id}")]],
            )
        else:
            self.telegram.send(HELP)

    def on_button(self, data: str, message_id: int) -> None:
        action, _, short_id = data.partition(":")
        decision = self.store.decision(short_id)
        if decision is None:
            self.telegram.send("I don't know that job any more.")
            return
        name = f"{decision.job.title}, {decision.job.company}"
        if action == "open":
            self.send_card(decision)
            return
        applications = self.agent.applications
        waiting = applications.waiting_for(short_id)
        expected = {"yes": "yes_or_no", "no": "yes_or_no", "post": "job_text", "retry": "retry"}
        if waiting is None or expected.get(action) != waiting:
            self.telegram.send(f"Already answered: {name}")
            return
        try:
            if action in ("yes", "no"):
                self._replace_buttons(message_id, "✅ Yes" if action == "yes" else "❌ No")
                if action == "yes" and decision.job.has_details:
                    self.telegram.send(f"Tailoring your CV for {name}.")
                state = applications.answer(short_id, action)
            elif action == "post":
                post = self.store.note("post") or ""
                self.store.set_note("post", None)
                self.store.set_note("wants_post", None)
                state = applications.answer(short_id, post)
            else:
                state = applications.retry(short_id)
        except (TelegramError, ConfigError):
            raise
        except Exception as err:  # noqa: BLE001 - keep the bot alive, the step can be retried
            log.exception("Step failed for %s", decision.job.id)
            reason = str(err) if isinstance(err, TrackerBusy) else type(err).__name__
            self.telegram.send(
                f"Stopped at {name}: {reason}", [[("Try again", f"retry:{short_id}")]]
            )
            return
        self.report(short_id, name, state)

    def report(self, short_id: str, name: str, state: dict) -> None:
        if self.agent.applications.waiting_for(short_id) == "job_text":
            self.store.set_note("wants_post", short_id)
            self.store.set_note("post", None)
            self.telegram.send(
                f"The LinkedIn alert has no job text. Open the post, copy it and send it here, "
                f"so I can tailor your CV for {name}."
            )
        elif state.get("status") == "applied":
            self.telegram.send_file(Path(state["pdf_path"]), cv_note(state))
        elif state.get("status") == "rejected":
            self.telegram.send(f"Moved to Rejected: {name}")

    def _replace_buttons(self, message_id: int, text: str) -> None:
        self.telegram.call(
            "editMessageReplyMarkup",
            chat_id=self.telegram.chat_id,
            message_id=message_id,
            reply_markup=_keyboard([[(text, "done:")]]),
        )

    # --- Main loop ----------------------------------------------------------------------

    def run(self) -> None:
        offset = int(self.store.note("telegram_offset") or 0)
        while True:
            try:
                self.scan_if_due()
                updates = self.telegram.call("getUpdates", offset=offset, timeout=50)
            except TelegramError as err:
                log.warning("Telegram: %s. Trying again in 10 seconds.", err)
                time.sleep(10)
                continue
            for update in updates:
                offset = update["update_id"] + 1
                self.store.set_note("telegram_offset", str(offset))
                try:
                    self.handle(update)
                except TelegramError as err:
                    log.warning("Telegram: %s", err)


def cv_note(state: dict) -> str:
    note = f"{state['tailored']['feedback']}\n\nAdded to the Applied tab."
    if state.get("restored"):
        note += f" {state['restored']} reworded lines failed the check, so I kept your own wording."
    return note
