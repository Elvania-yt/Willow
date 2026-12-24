"""Mot d'éveil : cette phrase s'adresse-t-elle à Willow ?

Pas de modèle à entraîner : pendant l'écoute permanente, Whisper transcrit
chaque phrase et WakeMatcher regarde si elle commence par « Willow ». Whisper
entend parfois « Willow » dans une phrase ordinaire (« Oui, l'eau est froide ») :
le mot seul ne suffit donc pas, la suite doit être une vraie commande. Toute
autre phrase est oubliée, sans trace dans le journal.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from rapidfuzz import fuzz

from willow.brain.normalize import tokenize
from willow.voice.stt import WILLOW_MISHEARD, fix_mets

NAME = "willow"
# Whisper écrit parfois le nom presque juste, même dit seul.
NEAR_NAMES = {"willo", "wilow", "willow", "willows"}
# Petits mots qu'on dit (ou que Whisper ajoute) avant le nom : « Oui, Willow, monte le son ».
BEFORE_NAME = {"oui", "ok", "okay", "hey", "he", "eh", "dis", "salut", "bonjour", "alors",
               "yes", "hi", "hello", "so"}
MAX_BEFORE = 2
# Sensibilité élevée : un premier mot qui ressemble au nom (« Wilou », « Hillow »).
LOOSE_SCORE = 70

# Modes d'écoute proposés à l'utilisateur. « Toujours à l'écoute » est rangé à part
# (voice.wake) car il n'est jamais synchronisé, contrairement à voice.mode.
LISTEN_MODES = ("hotkey", "wake", "text")


def listen_mode(settings) -> str:
    mode = settings.get("voice.mode")
    return "wake" if mode != "text" and settings.get("voice.wake") else mode


def set_listen_mode(settings, mode: str) -> None:
    settings.set("voice.wake", mode == "wake")
    settings.set("voice.mode", "text" if mode == "text" else "hotkey")


@dataclass(frozen=True)
class WakeCall:
    """On a appelé Willow. text vide : « Willow » seul, la commande va suivre."""

    text: str = ""

    @property
    def alone(self) -> bool:
        return not self.text


class WakeMatcher:
    """understands(texte) : cette phrase est-elle une commande bien comprise ?

    Jamais une commande approchante (« tu voulais dire… ? ») : presque toute
    phrase ordinaire ressemble un peu à une commande.
    answering() : une question de Willow attend une réponse (« Willow, le deuxième »).
    sensitivity() : low, le nom doit être net ; medium, ses erreurs de transcription
    connues passent aussi ; high, tout premier mot qui lui ressemble. Dans tous les
    cas, un nom qui n'est pas net doit être suivi d'une commande.
    """

    def __init__(self, understands: Callable[[str], bool],
                 answering: Callable[[], bool] = lambda: False,
                 sensitivity: Callable[[], str] = lambda: "medium"):
        self._understands = understands
        self._answering = answering
        self._sensitivity = sensitivity

    def match(self, text: str) -> WakeCall | None:
        tokens = tokenize(text)
        words = [t.norm for t in tokens]
        sure, used = _name(words, self._sensitivity())
        if not used:
            return None
        if used == len(words):
            return WakeCall() if sure else None
        rest = text[tokens[used].start:].strip()
        command = fix_mets(f"Willow, {rest}")
        if sure and self._answering():
            return WakeCall(command)
        return WakeCall(command) if self._understands(command) else None


def _name(words: list[str], sensitivity: str) -> tuple[bool, int]:
    """(nom nettement entendu, nombre de mots jusqu'au nom compris ; 0 : pas de nom)."""
    for start in range(min(MAX_BEFORE, len(words) - 1) + 1):
        if words[start] == NAME or words[start] in NEAR_NAMES:
            end = start + 1
            while end < len(words) and words[end] == NAME:  # « Willow, Willow ! »
                end += 1
            return True, end
        if words[start] not in BEFORE_NAME:
            break
    if sensitivity == "low":
        return False, 0
    for size in (3, 2, 1):  # « Oui, l'eau, ouvre Spotify »
        if len(words) > size and " ".join(words[:size]) in WILLOW_MISHEARD:
            return False, size
    if sensitivity == "high" and len(words) > 1 and fuzz.ratio(words[0], NAME) >= LOOSE_SCORE:
        return False, 1
    return False, 0
