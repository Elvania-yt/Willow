"""Répartiteur : texte → cerveau → plugin → réponse.

C'est le seul endroit qui exécute les plugins. Il garantit que :
- un plugin qui plante ne fait jamais tomber Willow (erreur notée, message clair) ;
- une intention « confirmation requise » n'est exécutée qu'après un oui ;
- une commande non comprise est toujours signalée, avec une suggestion si possible.

Il tourne hors du thread de l'interface et ne touche jamais à Qt.
"""

from __future__ import annotations

import logging

from willow.brain.base import Brain
from willow.brain.basic import BasicBrain
from willow.plugins.base import (
    IntentSpec,
    Plugin,
    PluginContext,
    Response,
    confirm,
    error,
)

log = logging.getLogger("willow.dispatcher")


class Dispatcher:
    def __init__(self, plugins: list[Plugin], ctx: PluginContext, brain: Brain | None = None):
        self.ctx = ctx
        ctx.plugins = plugins
        self._intents: dict[str, tuple[Plugin, IntentSpec]] = {}
        for plugin in plugins:
            for spec in plugin.intents:
                if spec.name in self._intents:
                    raise ValueError(f"Intention en double : {spec.name}")
                self._intents[spec.name] = (plugin, spec)
        self.brain = brain or BasicBrain([spec for _, spec in self._intents.values()])

    def handle(self, text: str) -> Response:
        """Traite une commande tapée (ou dite, en V1.5)."""
        result = self.brain.parse(text)
        log.info("Commande comprise : %s (score %.0f)", result.intent, result.score)
        if not result.understood:
            return self._not_understood(text, result.suggestion)

        plugin, spec = self._intents[result.intent]
        if spec.confirm:
            question = self.ctx.tr(spec.confirm_key or "confirm.generic")
            return confirm(question, lambda: self.run(plugin, spec, result.params))
        return self.run(plugin, spec, result.params)

    def run(self, plugin: Plugin, spec: IntentSpec, params: dict[str, str]) -> Response:
        """Exécute une intention en attrapant toute erreur du plugin."""
        try:
            response = plugin.execute(spec.name, params, self.ctx)
            if not isinstance(response, Response):
                raise TypeError(f"{plugin.id} a renvoyé {type(response).__name__}")
            return response
        except Exception:
            log.exception("Le plugin %s a planté sur %s", plugin.id, spec.name)
            return error(self.ctx.tr("error.plugin"))

    def safe_call(self, action, label: str = "action") -> Response:
        """Exécute une action différée (oui, choix…) avec la même protection."""
        try:
            response = action()
            if not isinstance(response, Response):
                raise TypeError(f"{label} a renvoyé {type(response).__name__}")
            return response
        except Exception:
            log.exception("Erreur pendant %s", label)
            return error(self.ctx.tr("error.plugin"))

    def _not_understood(self, text: str, suggestion: str | None) -> Response:
        message = self.ctx.tr("brain.not_understood", text=text.strip())
        if suggestion:
            question = f"{message} {self.ctx.tr('brain.did_you_mean', suggestion=suggestion)}"
            return confirm(question, lambda: self.handle(suggestion))
        return error(message)
