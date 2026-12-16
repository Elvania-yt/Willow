"""Rappels sauvegardés dans la base SQLite.

Ils survivent à l'arrêt de Willow et du PC : un rappel passé pendant que
Willow était fermé est montré au démarrage suivant (rappel manqué).
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from willow.core.database import Database

log = logging.getLogger("willow.reminders")

CHECK_SECONDS = 15


@dataclass(frozen=True)
class Reminder:
    id: int
    task: str
    due: datetime


def _iso(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat()


def _row(row) -> Reminder:
    return Reminder(row["id"], row["task"], datetime.fromisoformat(row["due"]))


class ReminderStore:
    def __init__(self, db: Database | None = None):
        self.db = db or Database()

    def add(self, task: str, due: datetime, now: datetime) -> Reminder:
        with self.db.connect() as conn:
            cur = conn.execute(
                "INSERT INTO reminders (task, due, created) VALUES (?, ?, ?)",
                (task, _iso(due), _iso(now)),
            )
            return Reminder(cur.lastrowid, task, due.replace(microsecond=0))

    def pending(self) -> list[Reminder]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT id, task, due FROM reminders WHERE done = 0 ORDER BY due, id"
            ).fetchall()
        return [_row(r) for r in rows]

    def take_due(self, now: datetime) -> list[Reminder]:
        """Rappels arrivés à échéance, marqués faits dans la même transaction."""
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT id, task, due FROM reminders WHERE done = 0 AND due <= ? ORDER BY due, id",
                (_iso(now),),
            ).fetchall()
            conn.executemany("UPDATE reminders SET done = 1 WHERE id = ?",
                             [(r["id"],) for r in rows])
        return [_row(r) for r in rows]

    def cancel(self, reminder_id: int) -> bool:
        with self.db.connect() as conn:
            cur = conn.execute("DELETE FROM reminders WHERE id = ? AND done = 0", (reminder_id,))
            return cur.rowcount > 0

    def cancel_all(self) -> int:
        with self.db.connect() as conn:
            return conn.execute("DELETE FROM reminders WHERE done = 0").rowcount


class ReminderChecker:
    """Thread qui regarde les rappels toutes les 15 s (arrêté par stop())."""

    def __init__(self, check: Callable[[], None], interval: float = CHECK_SECONDS):
        self._check = check
        self._interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="willow-reminders",
                                            daemon=True)
            self._thread.start()

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self._check()
            except Exception:  # la vérification suivante réessaiera
                log.exception("Vérification des rappels impossible")

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(2)
