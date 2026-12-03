"""SQLite storage for live conversations on the Linq number."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (event_id TEXT PRIMARY KEY, ts REAL);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id TEXT, handle TEXT, me INTEGER, text TEXT, ts REAL
);
CREATE INDEX IF NOT EXISTS messages_chat ON messages(chat_id, id);
CREATE TABLE IF NOT EXISTS opted_out (handle TEXT PRIMARY KEY, ts REAL);
"""


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(SCHEMA)

    def first_time_seen(self, event_id: str) -> bool:
        """True the first time we see an event id (Linq delivers at least once)."""
        cur = self.db.execute("INSERT OR IGNORE INTO events VALUES (?, ?)", (event_id, time.time()))
        self.db.commit()
        return cur.rowcount == 1

    def add(self, chat_id: str, handle: str, me: bool, text: str) -> int:
        cur = self.db.execute(
            "INSERT INTO messages (chat_id, handle, me, text, ts) VALUES (?, ?, ?, ?, ?)",
            (chat_id, handle, int(me), text, time.time()),
        )
        self.db.commit()
        return cur.lastrowid

    def last_inbound_id(self, chat_id: str) -> int:
        row = self.db.execute(
            "SELECT MAX(id) FROM messages WHERE chat_id = ? AND me = 0", (chat_id,)
        ).fetchone()
        return row[0] or 0

    def history(self, chat_id: str, limit: int = 40) -> list[dict]:
        rows = self.db.execute(
            "SELECT me, text FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT ?", (chat_id, limit)
        ).fetchall()[::-1]
        turns: list[dict] = []
        for me, text in rows:
            if turns and turns[-1]["me"] == bool(me):
                turns[-1]["texts"].append(text)
            else:
                turns.append({"me": bool(me), "texts": [text]})
        return turns

    def opt_out(self, handle: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO opted_out VALUES (?, ?)", (handle, time.time()))
        self.db.commit()

    def opt_in(self, handle: str) -> None:
        self.db.execute("DELETE FROM opted_out WHERE handle = ?", (handle,))
        self.db.commit()

    def is_opted_out(self, handle: str) -> bool:
        return self.db.execute("SELECT 1 FROM opted_out WHERE handle = ?", (handle,)).fetchone() is not None
