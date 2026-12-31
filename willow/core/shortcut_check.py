"""Vérifications de l'éditeur de raccourcis, sans rien exécuter.

L'éditeur du panneau (et la commande « quand je dis X, fais Y ») demandent ici :
- ce que Willow comprend d'une étape (« ouvre steam » → « ouvre Steam ») ;
- si une phrase perso cache une commande de Willow (elle passera avant) ;
- si une phrase est un mot de dialogue (oui, non…), interdit.

Rien n'est lancé : on ne fait que passer le texte au cerveau.
"""

from __future__ import annotations

from dataclasses import dataclass

from willow.brain.normalize import normalize_text
from willow.core.dispatcher import CANCEL, NO, SHORTCUT_MANAGEMENT, YES, Dispatcher

_DIALOG = (YES, NO, CANCEL)


@dataclass(frozen=True)
class StepCheck:
    ok: bool
    understood_as: str | None = None  # la commande telle que Willow la comprend
    confirm: bool = False  # action à confirmer (éteindre le PC…)
    nested: bool = False  # c'est la phrase d'un raccourci perso : interdit
    managing: bool = False  # crée ou supprime un raccourci : interdit dans une étape
    suggestion: str | None = None  # « tu voulais dire… » quand ce n'est pas sûr
    score: float = 0.0  # confiance du cerveau (0 à 100)


class ShortcutChecker:
    def __init__(self, dispatcher: Dispatcher):
        self._dispatcher = dispatcher

    @classmethod
    def standalone(cls, settings, translator) -> ShortcutChecker:
        """Un vérificateur autonome (panneau ouvert sans l'application, tests)."""
        from willow.plugins import create_plugins
        from willow.plugins.base import PluginContext

        from willow.core.shortcuts import ShortcutBook

        return cls(Dispatcher(create_plugins(), PluginContext(settings, translator),
                              shortcuts=ShortcutBook(settings)))

    def step(self, command: str) -> StepCheck:
        """Ce que ferait cette étape si la routine tournait maintenant."""
        # D'abord les raccourcis : l'utilisateur pense à son raccourci, même si
        # Willow comprend autre chose (« lance mon jeu » → appli « mon jeu »).
        book = self._dispatcher.shortcuts
        if book is not None and book.match(command)[0] is not None:
            return StepCheck(False, nested=True)
        chain = self._dispatcher.split_chain(command)
        if chain:
            checks = [self.step(part) for part in chain]
            return StepCheck(True, " → ".join(c.understood_as for c in checks),
                             any(c.confirm for c in checks), score=min(c.score for c in checks))
        result = self._dispatcher.brain.parse(command)
        if result.intent in SHORTCUT_MANAGEMENT:
            return StepCheck(False, result.matched, managing=True)
        if result.understood and result.intent not in _DIALOG:
            spec = self._dispatcher.intents[result.intent]
            return StepCheck(True, result.matched, bool(spec.confirm), score=result.score)
        return StepCheck(False, suggestion=result.suggestion)

    def conflict(self, phrase: str) -> str | None:
        """La commande de Willow que cette phrase perso remplacera, ou None."""
        result = self._dispatcher.brain.parse(phrase)
        if result.understood and result.intent not in _DIALOG:
            return result.matched
        return None

    def is_dialog_word(self, phrase: str) -> bool:
        """Vrai si la phrase serait prise pour oui / non / laisse tomber."""
        if normalize_text(phrase) in self.reserved():
            return True
        return self._dispatcher.brain.parse(phrase).intent in _DIALOG

    def reserved(self) -> set[str]:
        return self._dispatcher.reserved_phrases()

    def shortcuts(self):
        """Le carnet des raccourcis en service (ou None)."""
        return self._dispatcher.shortcuts
