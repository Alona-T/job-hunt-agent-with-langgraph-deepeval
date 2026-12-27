"""SQLite: jobs you have been shown, and facts already read, so nothing is paid for twice."""

from __future__ import annotations

import hashlib
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

from .models import Decision, Facts, Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS shown (
    short_id TEXT PRIMARY KEY, job_id TEXT, decision TEXT, shown_at TEXT);
CREATE TABLE IF NOT EXISTS facts (key TEXT PRIMARY KEY, facts TEXT);
CREATE TABLE IF NOT EXISTS notes (name TEXT PRIMARY KEY, value TEXT);
"""


class Store:
    def __init__(self, path: Path | str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # LangGraph reads postings in several threads.
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.lock = threading.Lock()
        self.db.executescript(SCHEMA)

    def _run(self, sql: str, args: tuple = ()) -> list[tuple]:
        with self.lock, self.db:
            return self.db.execute(sql, args).fetchall()

    def was_shown(self, job: Job) -> bool:
        return bool(self._run("SELECT 1 FROM shown WHERE short_id = ?", (job.short_id,)))

    def mark_shown(self, decision: Decision) -> None:
        self._run(
            "INSERT OR IGNORE INTO shown VALUES (?, ?, ?, ?)",
            (
                decision.job.short_id,
                decision.job.id,
                decision.model_dump_json(),
                datetime.now(UTC).isoformat(),
            ),
        )

    def decision(self, short_id: str) -> Decision | None:
        rows = self._run("SELECT decision FROM shown WHERE short_id = ?", (short_id,))
        return Decision.model_validate_json(rows[0][0]) if rows else None

    @staticmethod
    def _facts_key(job: Job, reader: str) -> str:
        text = "\n".join((reader, job.id, job.title, job.location, job.description))
        return hashlib.sha256(text.encode()).hexdigest()

    def facts(self, job: Job, reader: str) -> Facts | None:
        rows = self._run("SELECT facts FROM facts WHERE key = ?", (self._facts_key(job, reader),))
        return Facts.model_validate_json(rows[0][0]) if rows else None

    def save_facts(self, job: Job, reader: str, facts: Facts) -> None:
        self._run(
            "INSERT OR REPLACE INTO facts VALUES (?, ?)",
            (self._facts_key(job, reader), facts.model_dump_json()),
        )

    def note(self, name: str) -> str | None:
        rows = self._run("SELECT value FROM notes WHERE name = ?", (name,))
        return rows[0][0] if rows else None

    def set_note(self, name: str, value: str | None) -> None:
        if value is None:
            self._run("DELETE FROM notes WHERE name = ?", (name,))
        else:
            self._run("INSERT OR REPLACE INTO notes VALUES (?, ?)", (name, value))
