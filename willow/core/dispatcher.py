"""Répartiteur : texte → cerveau → plugin → réponse.

C'est le seul endroit qui exécute les plugins. Il garantit que :
- un plugin qui plante ne fait jamais tomber Willow (erreur notée, message clair) ;
- une intention « confirmation requise » n'est exécutée qu'après un oui ;
- une commande non comprise est toujours signalée, avec une suggestion si possible.

Il retient aussi la question en cours (oui/non ou liste de choix). Elle
expire à la fermeture de la barre et au bout de PENDING_TTL secondes : un
« oui » tapé plus tard ne doit jamais éteindre le PC par surprise.

Il tourne hors du thread de l'interface et ne touche jamais à Qt.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable

from willow.brain.base import Brain
from willow.brain.basic import BasicBrain
from willow.core.choices import parse_choice
from willow.plugins.base import (
    Choice,
    IntentSpec,
    Plugin,
    PluginContext,
    Response,
    ResponseKind,
    answer,
    confirm,
    error,
    silent,
)

log = logging.getLogger("willow.dispatcher")

PENDING_TTL = 120.0  # secondes

# Intentions de dialogue, déclarées par le plugin « Willow lui-même » mais
# traitées ici, car elles portent sur la question en cours.
YES, NO, CANCEL = "assistant.yes", "assistant.no", "assistant.cancel"


@dataclass
class _Pending:
    on_yes: Callable[[], Response] | None = None
    choices: list[Choice] | None = None
    created: float = 0.0


class Dispatcher:
    def __init__(self, plugins: list[Plugin], ctx: PluginContext, brain: Brain | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.ctx = ctx
        ctx.plugins = plugins
        self._clock = clock
        self._pending: _Pending | None = None
        self._intents: dict[str, tuple[Plugin, IntentSpec]] = {}
        for plugin in plugins:
            for spec in plugin.intents:
                if spec.name in self._intents:
                    raise ValueError(f"Intention en double : {spec.name}")
                self._intents[spec.name] = (plugin, spec)
        self.brain = brain or BasicBrain([spec for _, spec in self._intents.values()])

    # --- Entrées ------------------------------------------------------------------

    def handle(self, text: str) -> Response:
        """Traite une commande tapée (ou dite, en V1.5)."""
        pending = self._current_pending()

        if pending is not None and pending.choices:
            labels = [c.label for c in pending.choices]
            index = parse_choice(text, labels)
            if index is not None:
                return self.answer_choice(index)

        result = self.brain.parse(text)
        if not result.understood:
            # Correction acceptée une fois (« Tu voulais dire… ? » + oui) : retenue.
            alias = self.ctx.learned("alias", text)
            if alias:
                result = self.brain.parse(alias)
        log.info("Commande comprise : %s (score %.0f)", result.intent, result.score)

        if result.intent == CANCEL:
            self.clear_pending()
            return silent()
        if result.intent in (YES, NO):
            if pending is None or pending.on_yes is None:
                return answer(self.ctx.tr("dialog.nothing_pending"))
            return self.answer_confirmation(result.intent == YES)

        # Toute autre commande abandonne la question en cours.
        self.clear_pending()
        if not result.understood:
            return self._remember(self._not_understood(text, result.suggestion))

        plugin, spec = self._intents[result.intent]
        self.ctx.record_command(text, result.intent)
        if spec.confirm:
            question = self.ctx.tr(spec.confirm_key or "confirm.generic")
            return self._remember(confirm(question, lambda: self.run(plugin, spec, result.params)))
        return self._remember(self.run(plugin, spec, result.params))

    def answer_confirmation(self, yes: bool) -> Response:
        """Réponse à la question oui/non en cours (bouton ou texte)."""
        pending = self._current_pending()
        self.clear_pending()
        if pending is None or pending.on_yes is None:
            return answer(self.ctx.tr("dialog.expired")) if yes else silent()
        if not yes:
            return silent()
        return self._remember(self.safe_call(pending.on_yes, "confirmation"))

    def answer_choice(self, index: int) -> Response:
        """Choix d'une option de la liste en cours (bouton, numéro ou nom)."""
        pending = self._current_pending()
        self.clear_pending()
        if pending is None or not pending.choices:
            return answer(self.ctx.tr("dialog.expired"))
        if not 0 <= index < len(pending.choices):
            return error(self.ctx.tr("dialog.bad_choice", count=len(pending.choices)))
        return self._remember(self.safe_call(pending.choices[index].action, "choix"))

    def clear_pending(self) -> None:
        self._pending = None

    @property
    def intents(self) -> dict[str, IntentSpec]:
        """Toutes les intentions déclarées, par nom."""
        return {name: spec for name, (_, spec) in self._intents.items()}

    @property
    def has_pending(self) -> bool:
        return self._current_pending() is not None

    # --- Exécution --------------------------------------------------------------

    def run(self, plugin: Plugin, spec: IntentSpec, params: dict[str, str]) -> Response:
        """Exécute une intention en attrapant toute erreur du plugin."""
        return self.safe_call(lambda: plugin.execute(spec.name, params, self.ctx),
                              f"{plugin.id}/{spec.name}")

    def safe_call(self, action: Callable[[], Response], label: str = "action") -> Response:
        """Exécute une action en attrapant toute erreur."""
        try:
            response = action()
            if not isinstance(response, Response):
                raise TypeError(f"{label} a renvoyé {type(response).__name__}")
            return response
        except Exception:
            log.exception("Erreur pendant %s", label)
            return error(self.ctx.tr("error.plugin"))

    # --- Interne ----------------------------------------------------------------

    def _remember(self, response: Response) -> Response:
        """Retient la question posée par une réponse, pour la suite du dialogue."""
        if response.kind is ResponseKind.CONFIRM and response.on_yes is not None:
            self._pending = _Pending(on_yes=response.on_yes, created=self._clock())
        elif response.kind is ResponseKind.CHOICES and response.choices:
            self._pending = _Pending(choices=list(response.choices), created=self._clock())
        else:
            self._pending = None
        return response

    def _current_pending(self) -> _Pending | None:
        if self._pending is not None and self._clock() - self._pending.created > PENDING_TTL:
            log.info("Question en attente expirée")
            self._pending = None
        return self._pending

    def _accept_suggestion(self, text: str, suggestion: str) -> Response:
        self.ctx.learn("alias", text, suggestion)
        return self.handle(suggestion)

    def _not_understood(self, text: str, suggestion: str | None) -> Response:
        message = self.ctx.tr("brain.not_understood", text=text.strip())
        if suggestion:
            question = f"{message} {self.ctx.tr('brain.did_you_mean', suggestion=suggestion)}"
            return confirm(question, lambda: self._accept_suggestion(text, suggestion))
        return error(message)
