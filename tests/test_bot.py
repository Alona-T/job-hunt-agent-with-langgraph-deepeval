from job_hunt_agent.bot import handle_update
from job_hunt_agent.store import Store, short_id


class FakeTelegram:
    chat_id = "42"

    def __init__(self):
        self.calls = []

    def call(self, method, **payload):
        self.calls.append((method, payload))
        return {"ok": True}


def press(data, chat="42"):
    return {
        "update_id": 1,
        "callback_query": {
            "id": "cb1",
            "data": data,
            "message": {"message_id": 7, "chat": {"id": int(chat)}},
        },
    }


def test_save_button_records_feedback(tmp_path):
    store = Store(tmp_path / "t.sqlite3")
    store.mark_sent([("jsearch:abc", "SDET", "Acme", "https://x", "top", 90)])
    tg = FakeTelegram()
    assert handle_update(press(f"save:{short_id('jsearch:abc')}"), store, tg) == "save"
    assert store.saved() == [("SDET", "Acme", "https://x")]
    assert [m for m, _ in tg.calls] == ["answerCallbackQuery", "editMessageReplyMarkup"]


def test_press_from_other_chat_is_ignored(tmp_path):
    store = Store(tmp_path / "t.sqlite3")
    store.mark_sent([("j", "SDET", "Acme", "", "top", 90)])
    tg = FakeTelegram()
    assert handle_update(press(f"save:{short_id('j')}", chat="99"), store, tg) is None
    assert store.saved() == [] and tg.calls == []
