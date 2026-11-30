"""Listen for Save / Not interested button presses and record them.

Long-polls Telegram's getUpdates, so it needs no public webhook URL.
Run it in a terminal next to the scheduled digests: `job-hunt bot`.
"""

from __future__ import annotations

import logging

import requests

from .notifiers.telegram import TelegramNotifier
from .store import Store

log = logging.getLogger(__name__)
LABELS = {"save": "Saved 💾", "skip": "Hidden 🙅"}


def handle_update(update: dict, store: Store, tg: TelegramNotifier) -> str | None:
    cb = update.get("callback_query")
    if not cb:
        return None
    # Only accept presses from the chat the digest is sent to.
    if str(cb.get("message", {}).get("chat", {}).get("id")) != str(tg.chat_id):
        return None
    choice, _, short = (cb.get("data") or "").partition(":")
    job_id = store.job_for_short_id(short)
    if choice not in LABELS or job_id is None:
        tg.call("answerCallbackQuery", callback_query_id=cb["id"], text="Unknown job")
        return None
    store.record_feedback(job_id, choice)
    tg.call("answerCallbackQuery", callback_query_id=cb["id"], text=LABELS[choice])
    msg = cb["message"]
    tg.call(
        "editMessageReplyMarkup",
        chat_id=msg["chat"]["id"],
        message_id=msg["message_id"],
        reply_markup={"inline_keyboard": [[{"text": LABELS[choice], "callback_data": "noop:"}]]},
    )
    return choice


def poll(store: Store, tg: TelegramNotifier, once: bool = False) -> None:
    offset = None
    while True:
        try:
            data = tg.call(
                "getUpdates", offset=offset, timeout=50, allowed_updates=["callback_query"]
            )
        except requests.RequestException as err:
            log.warning("getUpdates failed: %s", err)
            if once:
                return
            continue
        for update in data.get("result", []):
            offset = update["update_id"] + 1
            handle_update(update, store, tg)
        if once:
            return
