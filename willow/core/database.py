"""Base SQLite de Willow (%APPDATA%\\Willow\\willow.db).

Une connexion courte par opération : la base sert à plusieurs threads
(vérification des rappels, commandes) sans partager d'objet sqlite3.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterator

from willow.core.paths import database_path

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS reminders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task TEXT NOT NULL,
        due TEXT NOT NULL,        -- heure locale ISO 8601
        created TEXT NOT NULL,
        done INTEGER NOT NULL DEFAULT 0
    )""",
    "CREATE INDEX IF NOT EXISTS reminders_due ON reminders (done, due)",
)


class Database:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else database_path()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Connexion dans une transaction (validée à la sortie, annulée sur erreur)."""
        with closing(sqlite3.connect(self.path, timeout=5)) as conn:
            conn.row_factory = sqlite3.Row
            self._ensure_schema(conn)
            with conn:
                yield conn

    @staticmethod
    def _ensure_schema(conn: sqlite3.Connection) -> None:
        # « IF NOT EXISTS » : quasi gratuit, et la base est recréée si on l'efface.
        with conn:
            for statement in SCHEMA:
                conn.execute(statement)
