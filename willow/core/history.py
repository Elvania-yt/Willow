"""Historique et apprentissage (réglage « Confidentialité »).

- historique des commandes comprises ;
- usage : les applis et fichiers souvent ouverts passent devant (bonus de
  0 à 3 points sur la note de ressemblance) ;
- corrections acceptées : « Tu voulais dire « ouvre Spotify » ? » + oui, ou
  un choix dans une liste, sont retenus pour la fois suivante.

Réglage désactivé : rien n'est noté ni utilisé. Rien de ce qui touche un
dossier interdit n'est jamais noté. Rien n'est synchronisé (cahier des charges).
"""

from __future__ import annotations

import logging
import math
from datetime import datetime

from willow.brain.normalize import normalize_text
from willow.core import forbidden
from willow.core.database import Database
from willow.core.settings import Settings

log = logging.getLogger("willow.history")

SETTING = "privacy.history_enabled"
MAX_BOOST = 3.0
MAX_HISTORY = 1000  # lignes gardées dans l'historique des commandes


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


class History:
    def __init__(self, settings: Settings, db: Database | None = None):
        self.settings = settings
        self.db = db or Database()

    @property
    def enabled(self) -> bool:
        return bool(self.settings.get(SETTING))

    def _forbidden_folders(self) -> list[str]:
        return list(self.settings.get(forbidden.SETTING) or [])

    def _is_private(self, text: str) -> bool:
        return forbidden.touches_forbidden(text, self._forbidden_folders())

    # --- Historique des commandes -----------------------------------------------

    def record_command(self, text: str, intent: str) -> None:
        if not self.enabled or self._is_private(text):
            return
        with self.db.connect() as conn:
            conn.execute("INSERT INTO history (ts, text, intent) VALUES (?, ?, ?)",
                         (_now(), text.strip(), intent))
            conn.execute(
                "DELETE FROM history WHERE id <= (SELECT MAX(id) FROM history) - ?",
                (MAX_HISTORY,),
            )

    def forget_texts(self, intents: list[str]) -> None:
        """Vide les phrases déjà notées pour ces intentions (versions jusqu'à la 3.1.0)."""
        marks = ", ".join("?" * len(intents))
        with self.db.connect() as conn:
            conn.execute(f"UPDATE history SET text = '' WHERE text != '' AND intent IN ({marks})",
                         intents)

    def commands(self) -> list[tuple[str, str]]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT text, intent FROM history ORDER BY id").fetchall()
        return [(r["text"], r["intent"]) for r in rows]

    # --- Usage ------------------------------------------------------------------

    def record_use(self, kind: str, key: str) -> None:
        if not self.enabled or self._is_private(key):
            return
        with self.db.connect() as conn:
            conn.execute(
                """INSERT INTO usage (kind, key, count, last_used) VALUES (?, ?, 1, ?)
                   ON CONFLICT (kind, key) DO UPDATE
                   SET count = count + 1, last_used = excluded.last_used""",
                (kind, key, _now()),
            )

    def usage_boost(self, kind: str, key: str) -> float:
        """0 jamais ouvert, 1 une fois, 2 trois fois, 3 sept fois et plus."""
        if not self.enabled:
            return 0.0
        with self.db.connect() as conn:
            row = conn.execute("SELECT count FROM usage WHERE kind = ? AND key = ?",
                               (kind, key)).fetchone()
        return min(MAX_BOOST, math.log2(1 + row["count"])) if row else 0.0

    # --- Corrections retenues ---------------------------------------------------

    def learn(self, kind: str, phrase: str, target: str) -> None:
        phrase = normalize_text(phrase)
        if not phrase or not self.enabled or self._is_private(target):
            return
        with self.db.connect() as conn:
            conn.execute(
                """INSERT INTO learned (kind, phrase, target, created) VALUES (?, ?, ?, ?)
                   ON CONFLICT (kind, phrase) DO UPDATE
                   SET target = excluded.target, created = excluded.created""",
                (kind, phrase, target, _now()),
            )

    def learned(self, kind: str, phrase: str) -> str | None:
        phrase = normalize_text(phrase)
        if not phrase or not self.enabled:
            return None
        with self.db.connect() as conn:
            row = conn.execute("SELECT target FROM learned WHERE kind = ? AND phrase = ?",
                               (kind, phrase)).fetchone()
        return row["target"] if row else None

    # --- Effacement ---------------------------------------------------------------

    def clear(self) -> None:
        """Bouton « Effacer l'historique » : historique, usage et corrections."""
        with self.db.connect() as conn:
            for table in ("history", "usage", "learned"):
                conn.execute(f"DELETE FROM {table}")
        log.info("Historique effacé")

    def purge_forbidden(self) -> None:
        """Un dossier vient d'être interdit : on oublie ce qui s'y trouvait."""
        folders = self._forbidden_folders()
        if not folders:
            return
        with self.db.connect() as conn:
            for table, column in (("history", "text"), ("usage", "key"), ("learned", "target")):
                rows = conn.execute(f"SELECT rowid AS rid, {column} AS value FROM {table}").fetchall()
                doomed = [(r["rid"],) for r in rows
                          if forbidden.touches_forbidden(r["value"], folders)]
                conn.executemany(f"DELETE FROM {table} WHERE rowid = ?", doomed)
