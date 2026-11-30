"""Telegram: one message per job, each with Save and Not interested buttons.

Uses the Bot API directly over HTTPS. Button presses are read by
`job-hunt bot` (see bot.py).
"""

from __future__ import annotations

import requests

from ..models import Analysis, Bucket
from ..store import short_id
from .digest import HEADINGS, format_job

API = "https://api.telegram.org/bot{token}/{method}"
EMOJI = {Bucket.TOP: "🟢", Bucket.MAYBE: "🟡", Bucket.UNKNOWN: "⚪"}


class TelegramNotifier:
    name = "telegram"

    def __init__(self, token: str, chat_id: str, session: requests.Session | None = None):
        self.token = token
        self.chat_id = chat_id
        self.session = session or requests.Session()

    def call(self, method: str, **payload) -> dict:
        resp = self.session.post(
            API.format(token=self.token, method=method), json=payload, timeout=20
        )
        resp.raise_for_status()
        return resp.json()

    def send(self, analyses: list[Analysis]) -> None:
        if not analyses:
            self.call("sendMessage", chat_id=self.chat_id, text="No new matching jobs today.")
            return
        counts = ", ".join(
            f"{sum(a.bucket == b for a in analyses)} {h.split(' (')[0].lower()}"
            for b, h in HEADINGS.items()
        )
        self.call("sendMessage", chat_id=self.chat_id, text=f"{len(analyses)} new jobs: {counts}")
        for a in analyses:
            sid = short_id(a.job.id)
            self.call(
                "sendMessage",
                chat_id=self.chat_id,
                text=f"{EMOJI.get(a.bucket, '')} {format_job(a)}",
                disable_web_page_preview=True,
                reply_markup={
                    "inline_keyboard": [
                        [
                            {"text": "💾 Save", "callback_data": f"save:{sid}"},
                            {"text": "🙅 Not interested", "callback_data": f"skip:{sid}"},
                        ]
                    ]
                },
            )
