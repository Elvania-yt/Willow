"""Synchronisation des réglages (V4) : qui gagne, et ce qu'il faut envoyer.

Aucun accès réseau ici. SyncState (sync.json) retient, pour chaque réglage, la
dernière valeur commune à ce PC et au compte (« base ») et l'heure du dernier
changement fait ici. On sait ainsi qui a changé quoi :
- changé d'un seul côté : ce côté gagne ;
- changé des deux côtés : le plus récent gagne ;
- raccourcis perso : fusionnés un par un, pour ne jamais perdre une routine
  ajoutée ici parce qu'une autre l'a été sur un autre PC.

Première connexion d'un PC : ce qui est en ligne gagne (on vient retrouver ses
réglages), les raccourcis des deux côtés sont gardés, et un historique
désactivé d'un côté le reste.

Seuls les réglages « synced » de SCHEMA passent par ici : jamais les dossiers
interdits, le raccourci clavier ni le micro.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import threading
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from willow.brain.normalize import normalize_text
from willow.core import shortcuts
from willow.core.settings import SCHEMA, Settings
from willow.core.shortcuts import Shortcut

log = logging.getLogger("willow.sync")

SYNCED = {s.key: s for s in SCHEMA if s.synced}
HISTORY = "privacy.history_enabled"
_MISSING = object()


def same(a: Any, b: Any) -> bool:
    """Égalité stricte (True n'est pas 1), sans tenir compte de l'ordre des clés."""
    if a is _MISSING or b is _MISSING:
        return a is b
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


class SyncState:
    """Mémoire de la synchronisation. Utilisable depuis plusieurs threads."""

    def __init__(self, path: Path, clock: Callable[[], float] = time.time):
        self.path, self._clock = Path(path), clock
        self._lock = threading.RLock()
        self.user_id = ""
        self.last_sync = 0.0
        self._base: dict[str, Any] = {}
        self._changed: dict[str, float] = {}  # heure du PC
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            base, changed = data["base"], data["changed"]
            if not isinstance(base, dict) or not isinstance(changed, dict):
                raise ValueError
            changed = {k: float(v) for k, v in changed.items()}
            user_id, last_sync = str(data["user_id"]), float(data["last_sync"])
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log.warning("sync.json illisible (%s) : la synchronisation repart de zéro",
                        type(exc).__name__)
            return
        self._base, self._changed = base, changed
        self.user_id, self.last_sync = user_id, last_sync

    def save(self) -> None:
        with self._lock:
            data = {"user_id": self.user_id, "last_sync": self.last_sync,
                    "base": self._base, "changed": self._changed}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)

    def clear(self) -> None:
        with self._lock:
            self.user_id, self.last_sync, self._base, self._changed = "", 0.0, {}, {}
            self.path.unlink(missing_ok=True)

    def use_account(self, user_id: str) -> None:
        """Un autre compte : ce qui était retenu ne vaut plus rien."""
        with self._lock:
            if self.user_id != user_id:
                self.clear()
                self.user_id = user_id
                self.save()

    def note_change(self, key: str, value: Any) -> bool:
        """Un réglage vient de changer. True s'il faut l'envoyer."""
        with self._lock:
            if key not in SYNCED or same(value, self.base(key)):
                return False
            self._changed[key] = self._clock()
            self.save()
            return True

    def base(self, key: str) -> Any:
        return self._base.get(key, _MISSING)

    def set_base(self, key: str, value: Any) -> None:
        with self._lock:
            self._base[key] = copy.deepcopy(value)

    def changed_at(self, key: str) -> float:
        return self._changed.get(key) or self._clock()

    def is_pending(self, key: str) -> bool:
        return key in self._changed

    def settle(self, key: str) -> None:
        with self._lock:
            self._changed.pop(key, None)


@dataclass
class Plan:
    apply: dict[str, Any] = field(default_factory=dict)  # à changer sur ce PC
    push: list[dict] = field(default_factory=list)  # à envoyer


def _parse(rows: list[dict]) -> tuple[dict[str, tuple[Any, float]], set[str]]:
    """Réglages en ligne que cette version de Willow accepte, et clés connues dont
    la valeur ne lui convient pas (écrite par une version plus récente ?)."""
    known: dict[str, tuple[Any, float]] = {}
    refused: set[str] = set()
    for row in rows:
        try:
            key, value = row["key"], row["value"]
            when = datetime.fromisoformat(row["changed_at"]).timestamp()
        except (KeyError, TypeError, ValueError):
            continue
        if key in SYNCED and SYNCED[key].is_valid(value):
            known[key] = (value, when)
        elif key in SYNCED:
            log.warning("Valeur en ligne invalide pour %s : ignorée", key)
            refused.add(key)
    return known, refused


def make_plan(settings: Settings, state: SyncState, rows: list[dict],
              clock_offset: float = 0.0) -> Plan:
    """Compare ce PC, le compte et la dernière valeur commune. La base devient la
    valeur en ligne ; un réglage envoyé ne la remplace qu'une fois accepté."""
    plan = Plan()
    online, refused = _parse(rows)

    def push(key: str, value: Any, after: float = 0.0) -> None:
        when = max(state.changed_at(key) + clock_offset, after + 0.001 if after else 0.0)
        plan.push.append({"key": key, "value": value, "changed_at":
                          datetime.fromtimestamp(when, timezone.utc).isoformat()})

    for key in SYNCED:
        mine, base = settings.get(key), state.base(key)
        if key not in online:
            if key not in refused or state.is_pending(key):
                push(key, mine)
            continue
        theirs, when = online[key]
        state.set_base(key, theirs)
        if same(mine, theirs):
            state.settle(key)
            continue
        i_changed, they_changed = not same(mine, base), not same(theirs, base)
        if not i_changed:
            result = theirs
        elif not they_changed:
            result = mine
        elif key == shortcuts.SETTING:
            result = merge_shortcuts([] if base is _MISSING else base, mine, theirs,
                                     state.changed_at(key) + clock_offset > when)
        elif base is _MISSING:  # première connexion de ce PC
            result = False if key == HISTORY else theirs
        else:
            result = mine if state.changed_at(key) + clock_offset > when else theirs
        if not same(result, mine):
            plan.apply[key] = result
        if not same(result, theirs):
            push(key, result, when)
        else:
            state.settle(key)
    return plan


def accept(settings: Settings, state: SyncState, sent: list[dict], taken: list[dict]) -> bool:
    """Après l'envoi. True si tout a été pris ; sinon un autre PC a été plus rapide,
    et il faut recommencer pour recevoir son changement."""
    keys = {row.get("key") for row in taken if isinstance(row, dict)}
    for row in sent:
        key = row["key"]
        if key not in keys:
            continue
        state.set_base(key, row["value"])
        if same(settings.get(key), row["value"]):
            state.settle(key)  # sinon : rechangé pendant l'envoi, partira ensuite
    return all(row["key"] in keys for row in sent)


def merge_shortcuts(base: list, mine: list, theirs: list, mine_is_newer: bool) -> list:
    """Fusion raccourci par raccourci (par identifiant)."""
    def by_id(items: list) -> dict[str, dict]:
        return {i["id"]: i for i in items if isinstance(i, dict) and isinstance(i.get("id"), str)}

    old, here, there = by_id(base), by_id(mine), by_id(theirs)
    merged: list[dict] = []
    for ident in [*there, *(i for i in here if i not in there)]:
        a, b, z = (side.get(ident, _MISSING) for side in (here, there, old))
        if same(a, z):
            kept = b
        elif same(b, z):
            kept = a
        elif a is _MISSING or b is _MISSING:
            kept = b if a is _MISSING else a  # modifié d'un côté, supprimé de l'autre : gardé
        else:
            kept = a if mine_is_newer else b
        if kept is not _MISSING:
            merged.append(kept)
    return _without_clashes(merged)


def _without_clashes(items: list[dict]) -> list[dict]:
    """Deux raccourcis venus de deux PC peuvent avoir la même phrase. Identiques, il
    en reste un ; différents, le second perd la phrase, ou reçoit « phrase 2 »."""
    kept: list[dict] = []
    seen: list[Shortcut] = []
    taken: set[str] = set()
    for item in items:
        try:
            shortcut = Shortcut.from_dict(item)
        except (ValueError, TypeError):
            continue
        if any((s.name, s.phrases, s.steps) == (shortcut.name, shortcut.phrases, shortcut.steps)
               for s in seen):
            continue
        free = tuple(p for p in shortcut.phrases if normalize_text(p) not in taken)
        if not free and shortcut.phrases:
            stem = shortcut.phrases[0][:shortcuts.MAX_PHRASE - 4]
            number = 2
            while normalize_text(f"{stem} {number}") in taken:
                number += 1
            free = (f"{stem} {number}",)
        if free != shortcut.phrases:
            shortcut = replace(shortcut, phrases=free)
            item = shortcut.to_dict()
        kept.append(item)
        seen.append(shortcut)
        taken.update(normalize_text(p) for p in shortcut.phrases)
    if len(kept) > shortcuts.MAX_SHORTCUTS:
        log.warning("Trop de raccourcis perso après fusion : %d en trop",
                    len(kept) - shortcuts.MAX_SHORTCUTS)
    return kept[:shortcuts.MAX_SHORTCUTS]
