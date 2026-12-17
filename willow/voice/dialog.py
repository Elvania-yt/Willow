"""Réponses dites à une question de Willow (oui/non, choix dans une liste).

À l'oral, une erreur de transcription ne doit jamais valider une action :
« oui » n'est accepté que s'il est net (une formule connue, mot pour mot),
jamais par ressemblance. Au moindre doute, la réponse est « pas claire » et
Willow redemande.
"""

from __future__ import annotations

from enum import Enum

from willow.brain.base import Brain
from willow.brain.normalize import normalize_text
from willow.core.choices import parse_choice
from willow.core.dispatcher import CANCEL, NO, YES
from willow.plugins.base import IntentSpec


class Reply(Enum):
    YES = "yes"
    NO = "no"  # « non », « annule », « laisse tomber »…
    CHOICE = "choice"
    OTHER = "other"  # une autre commande, bien comprise : la question est abandonnée
    UNCLEAR = "unclear"


# Mots de politesse ou d'appel sans importance autour d'une réponse.
_FILLER = {"willow", "merci", "please", "stp", "svp"}


def _core(text: str) -> str:
    words = [w for w in normalize_text(text).split() if w not in _FILLER]
    # « oui oui », « non non » : une seule fois.
    deduped = [w for i, w in enumerate(words) if i == 0 or w != words[i - 1]]
    return " ".join(deduped)


class DialogReplies:
    """Classe une phrase entendue pendant une question."""

    def __init__(self, brain: Brain, intents: dict[str, IntentSpec]):
        self.brain = brain
        self._phrases = {
            name: {_core(p) for p in intents[name].phrases} - {""}
            for name in (YES, NO, CANCEL) if name in intents
        }

    def _exact(self, text: str) -> Reply | None:
        core = _core(text)
        if core in self._phrases.get(YES, ()):
            return Reply.YES
        if core in self._phrases.get(NO, ()) or core in self._phrases.get(CANCEL, ()):
            return Reply.NO
        return None

    def _other_command(self, text: str) -> bool:
        result = self.brain.parse(text)
        return result.understood and result.intent not in (YES, NO, CANCEL)

    def confirmation(self, text: str) -> Reply:
        exact = self._exact(text)
        if exact is not None:
            return exact
        return Reply.OTHER if self._other_command(text) else Reply.UNCLEAR

    def choice(self, text: str, labels: list[str]) -> tuple[Reply, int | None]:
        index = parse_choice(text, labels)
        if index is not None:
            return Reply.CHOICE, index
        exact = self._exact(text)
        if exact is Reply.NO:
            return Reply.NO, None
        if exact is None and self._other_command(text):
            return Reply.OTHER, None
        return Reply.UNCLEAR, None  # « oui » seul ne dit pas lequel
