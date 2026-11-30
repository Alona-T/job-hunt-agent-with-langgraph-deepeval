"""SQLite: which jobs were already sent, and your Save / Not interested choices."""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS seen (
    job_id TEXT PRIMARY KEY,
    short_id TEXT UNIQUE,
    title TEXT,
    company TEXT,
    url TEXT,
    bucket TEXT,
    fit_score INTEGER,
    sent_at TEXT
);
CREATE TABLE IF NOT EXISTS feedback (
    job_id TEXT PRIMARY KEY,
    choice TEXT CHECK (choice IN ('save', 'skip')),
    at TEXT
);
"""


def short_id(job_id: str) -> str:
    """Telegram button data is limited to 64 bytes, so buttons carry a short hash."""
    return hashlib.sha1(job_id.encode()).hexdigest()[:12]


class Store:
    def __init__(self, path: Path | str):
        self.conn = sqlite3.connect(str(path))
        self.conn.executescript(SCHEMA)

    def unseen(self, job_ids: list[str]) -> set[str]:
        if not job_ids:
            return set()
        marks = ",".join("?" * len(job_ids))
        rows = self.conn.execute(f"SELECT job_id FROM seen WHERE job_id IN ({marks})", job_ids)
        return set(job_ids) - {r[0] for r in rows}

    def mark_sent(self, rows: list[tuple[str, str, str, str, str, int]]) -> None:
        """rows: (job_id, title, company, url, bucket, fit_score)."""
        now = datetime.now(UTC).isoformat()
        self.conn.executemany(
            "INSERT OR IGNORE INTO seen VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(r[0], short_id(r[0]), *r[1:], now) for r in rows],
        )
        self.conn.commit()

    def job_for_short_id(self, short: str) -> str | None:
        row = self.conn.execute("SELECT job_id FROM seen WHERE short_id = ?", (short,)).fetchone()
        return row[0] if row else None

    def record_feedback(self, job_id: str, choice: str) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO feedback VALUES (?, ?, ?)",
            (job_id, choice, datetime.now(UTC).isoformat()),
        )
        self.conn.commit()

    def saved(self) -> list[tuple[str, str, str]]:
        return list(
            self.conn.execute(
                "SELECT s.title, s.company, s.url FROM feedback f JOIN seen s USING (job_id) "
                "WHERE f.choice = 'save' ORDER BY f.at DESC"
            )
        )
