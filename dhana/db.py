"""Small SQLite store: unmatched questions (for the admin) and skill key-value data."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS unmatched (
                    id INTEGER PRIMARY KEY, ts REAL, text TEXT, best_skill TEXT, score REAL);
                CREATE TABLE IF NOT EXISTS kv (
                    skill TEXT, key TEXT, value TEXT, PRIMARY KEY (skill, key));
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY, user TEXT, due REAL, text TEXT, delivered INTEGER DEFAULT 0);
                """
            )
            self._db.commit()

    def log_unmatched(self, text: str, best_skill: str | None, score: float) -> None:
        with self._lock:
            self._db.execute("INSERT INTO unmatched (ts, text, best_skill, score) VALUES (?,?,?,?)",
                             (time.time(), text, best_skill, score))
            self._db.commit()

    def list_unmatched(self, limit: int = 200) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, ts, text, best_skill, score FROM unmatched ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(id=r[0], ts=r[1], text=r[2], best_skill=r[3], score=r[4]) for r in rows]

    def add_reminder(self, user: str, due: float, text: str) -> int:
        with self._lock:
            cur = self._db.execute("INSERT INTO reminders (user, due, text) VALUES (?,?,?)", (user, due, text))
            self._db.commit()
            return cur.lastrowid

    def due_reminders(self, user: str) -> list[dict]:
        """Reminders that are due for this browser; marks them delivered."""
        with self._lock:
            rows = self._db.execute(
                "SELECT id, due, text FROM reminders WHERE user=? AND delivered=0 AND due<=? ORDER BY due",
                (user, time.time())).fetchall()
            if rows:
                self._db.executemany("UPDATE reminders SET delivered=1 WHERE id=?", [(r[0],) for r in rows])
                self._db.commit()
        return [dict(id=r[0], due=r[1], text=r[2]) for r in rows]

    def delete_unmatched(self, item_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM unmatched WHERE id = ?", (item_id,))
            self._db.commit()
