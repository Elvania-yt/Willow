"""Raccourcis perso (V2) : alias et routines.

Un raccourci a un nom, une ou plusieurs phrases qui le déclenchent, et des
étapes. Une étape est une commande Willow écrite normalement (« ouvre Teams »)
ou une attente (« attendre 5 s »). Une seule étape : c'est un alias ; plusieurs :
une routine.

Rangement : réglage synchronisable « shortcuts.items », une liste d'objets
JSON. Un élément abîmé (fichier modifié à la main…) est ignoré et signalé
dans le journal, sans perdre les autres ni planter Willow.

Le journal ne contient jamais le texte d'un raccourci (une étape peut nommer
un fichier perso) : seulement des nombres.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field

from willow.brain.base import ParseResult
from willow.brain.basic import BasicBrain
from willow.brain.normalize import normalize_text
from willow.plugins.base import IntentSpec

log = logging.getLogger("willow.shortcuts")

SETTING = "shortcuts.items"
MAX_SHORTCUTS = 100
MAX_PHRASES = 10
MAX_STEPS = 20
MAX_NAME = 60
MAX_PHRASE = 80
MAX_COMMAND = 200
MIN_WAIT, MAX_WAIT = 1, 60  # secondes, pour une étape
MAX_TOTAL_WAIT = 120  # secondes, pour toute la routine


@dataclass(frozen=True)
class Step:
    command: str = ""  # commande Willow, ou vide pour une attente
    wait: int = 0  # secondes d'attente, ou 0 pour une commande

    @property
    def is_wait(self) -> bool:
        return self.wait > 0

    def to_dict(self) -> dict:
        return {"wait": self.wait} if self.is_wait else {"do": self.command}

    @classmethod
    def from_dict(cls, data) -> Step:
        if not isinstance(data, dict):
            raise ValueError("étape : objet attendu")
        if "wait" in data:
            wait = data["wait"]
            if type(wait) is not int:
                raise ValueError("attente : nombre entier attendu")
            return cls(wait=wait)
        command = data.get("do")
        if not isinstance(command, str):
            raise ValueError("étape : texte attendu")
        return cls(command=command.strip())


@dataclass(frozen=True)
class Shortcut:
    name: str
    phrases: tuple[str, ...]
    steps: tuple[Step, ...]
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def is_routine(self) -> bool:
        return len(self.steps) > 1

    @property
    def commands(self) -> list[str]:
        return [s.command for s in self.steps if not s.is_wait]

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "phrases": list(self.phrases),
                "steps": [s.to_dict() for s in self.steps]}

    @classmethod
    def from_dict(cls, data) -> Shortcut:
        if not isinstance(data, dict):
            raise ValueError("raccourci : objet attendu")
        name, phrases, steps = data.get("name"), data.get("phrases"), data.get("steps")
        ident = data.get("id") or uuid.uuid4().hex
        if not isinstance(name, str) or not isinstance(ident, str):
            raise ValueError("raccourci : nom invalide")
        if not isinstance(phrases, list) or not all(isinstance(p, str) for p in phrases):
            raise ValueError("raccourci : phrases invalides")
        if not isinstance(steps, list):
            raise ValueError("raccourci : étapes invalides")
        return cls(name.strip(), tuple(p.strip() for p in phrases),
                   tuple(Step.from_dict(s) for s in steps), ident)


def problems(shortcut: Shortcut, others: list[Shortcut] = (),
             reserved: set[str] = frozenset()) -> list[str]:
    """Ce qui empêche d'enregistrer ce raccourci (clés de texte), vide si tout va bien.

    reserved : phrases normalisées interdites (oui, non, laisse tomber…), qui
    casseraient les dialogues de Willow."""
    found: list[str] = []
    if not shortcut.name or len(shortcut.name) > MAX_NAME:
        found.append("shortcuts.error.name")
    phrases = [normalize_text(p) for p in shortcut.phrases]
    if not phrases or len(phrases) > MAX_PHRASES:
        found.append("shortcuts.error.phrase_count")
    if any(not p or len(raw) > MAX_PHRASE or "{" in raw or "}" in raw
           for p, raw in zip(phrases, shortcut.phrases)):
        found.append("shortcuts.error.phrase")
    if len(set(phrases)) != len(phrases):
        found.append("shortcuts.error.phrase_twice")
    if any(p in reserved for p in phrases):
        found.append("shortcuts.error.phrase_reserved")
    taken = {normalize_text(p) for o in others if o.id != shortcut.id for p in o.phrases}
    if any(p in taken for p in phrases):
        found.append("shortcuts.error.phrase_taken")
    if not shortcut.steps or len(shortcut.steps) > MAX_STEPS or not shortcut.commands:
        found.append("shortcuts.error.step_count")
    for step in shortcut.steps:
        if step.is_wait:
            if not MIN_WAIT <= step.wait <= MAX_WAIT:
                found.append("shortcuts.error.wait")
                break
        elif not step.command or len(step.command) > MAX_COMMAND:
            found.append("shortcuts.error.command")
            break
    if sum(s.wait for s in shortcut.steps) > MAX_TOTAL_WAIT:
        found.append("shortcuts.error.total_wait")
    return found


def load(settings) -> list[Shortcut]:
    """Les raccourcis valides du réglage ; les autres sont ignorés (et notés)."""
    kept: list[Shortcut] = []
    broken = 0
    for data in settings.get(SETTING)[:MAX_SHORTCUTS]:
        try:
            shortcut = Shortcut.from_dict(data)
        except (ValueError, TypeError):
            broken += 1
            continue
        if problems(shortcut, kept) or any(s.id == shortcut.id for s in kept):
            broken += 1
            continue
        kept.append(shortcut)
    if broken:
        log.warning("%d raccourci(s) perso abîmé(s) ignoré(s)", broken)
    return kept


def save(settings, shortcuts: list[Shortcut]) -> None:
    """Enregistre la liste entière (déjà vérifiée par l'éditeur)."""
    if len(shortcuts) > MAX_SHORTCUTS:
        raise ValueError("trop de raccourcis")
    for index, shortcut in enumerate(shortcuts):
        if problems(shortcut, shortcuts[:index]):
            raise ValueError("raccourci invalide")
    settings.set(SETTING, [s.to_dict() for s in shortcuts])
    log.info("Raccourcis perso enregistrés (%d)", len(shortcuts))


INTENT_PREFIX = "shortcut:"


class ShortcutBook:
    """Les raccourcis en service, et le cerveau qui reconnaît leurs phrases.

    Rechargé dès que le réglage change (éditeur du panneau) : la modification
    s'applique tout de suite. Le remplacement est d'un bloc, donc sûr même si
    une commande est en cours dans un autre thread."""

    def __init__(self, settings):
        self._settings = settings
        self._state: tuple[dict[str, Shortcut], BasicBrain] = ({}, BasicBrain([]))
        self.reload()
        settings.subscribe(self._on_setting_changed)

    def _on_setting_changed(self, key: str, _value) -> None:
        if key == SETTING:
            self.reload()

    def reload(self) -> None:
        items = load(self._settings)
        specs = [IntentSpec(INTENT_PREFIX + s.id, s.phrases, ()) for s in items]
        self._state = ({s.id: s for s in items}, BasicBrain(specs))

    @property
    def items(self) -> list[Shortcut]:
        return list(self._state[0].values())

    def match(self, text: str) -> tuple[Shortcut | None, ParseResult]:
        """Le raccourci dont une phrase correspond (même avec des fautes), ou None."""
        by_id, brain = self._state
        result = brain.parse(text)
        if result.understood:
            return by_id.get(result.intent.removeprefix(INTENT_PREFIX)), result
        return None, result
