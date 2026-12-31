"""Plugin Applis : « ouvre Spotify », « lance Word », « open Discord ».

La plupart des demandes arrivent par « ouvre X » (plugin open), qui
interroge resolve_open(). « ouvre l'appli X » / « lance le jeu X » visent
directement ce plugin.
"""

from __future__ import annotations

import logging
from typing import Callable

from willow.plugins.base import (
    IntentSpec,
    OpenMatch,
    Plugin,
    PluginContext,
    Response,
    error,
    silent,
)
from willow.plugins.open import MAYBE_SCORE, PERFECT_SCORE, SURE_SCORE, best_guess, not_found, pick
from willow.services.app_index import AppEntry, AppIndex, launch

log = logging.getLogger("willow.apps")


class AppsPlugin(Plugin):
    id = "apps"
    help_key = "help.apps"
    intents = (
        IntentSpec(
            "apps.open",
            ("ouvre l'appli {target}", "ouvre l'application {target}", "lance l'appli {target}",
             "lance l'application {target}", "ouvre le logiciel {target}",
             "lance le logiciel {target}", "lance le programme {target}",
             "lance le jeu {target}", "ouvre le jeu {target}"),
            ("open the app {target}", "open app {target}", "launch the app {target}",
             "launch the application {target}", "open the program {target}",
             "launch the game {target}", "start the game {target}"),
        ),
    )

    def __init__(self, index: AppIndex | None = None,
                 launcher: Callable[[AppEntry], None] | None = None):
        self.index = index or AppIndex()
        self._launch = launcher or (lambda entry: launch(entry))

    def start(self, ctx: PluginContext) -> None:
        self.index.refresh()

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        target = params["target"]
        matches = self.resolve_open(target, ctx)
        games = ctx.plugin("games")
        if games is not None and all(m.score < PERFECT_SCORE for m in matches):
            matches += games.resolve_open(target, ctx)  # « lance le jeu Minecraft »
        response = pick(matches, target, ctx)
        if response is not None:
            return response
        return not_found(target, ctx, best_guess(matches))

    def resolve_open(self, target: str, ctx: PluginContext) -> list[OpenMatch]:
        results = self.index.search(target)
        # Rien de sûr et index un peu ancien : une appli vient peut-être d'être installée.
        if (not results or results[0][1] < SURE_SCORE) and self.index.is_stale():
            self.index.refresh()
            results = self.index.search(target)
        return [OpenMatch(entry.name, self._boosted(score, entry, ctx), self._opener(entry, ctx))
                for entry, score in results
                if entry.source != "shortcut" or not ctx.is_forbidden(entry.target)]

    def open_entry(self, entry: AppEntry, ctx: PluginContext) -> Response:
        return self._opener(entry, ctx)()

    @staticmethod
    def _boosted(score: float, entry: AppEntry, ctx: PluginContext) -> float:
        """Applis souvent ouvertes : jusqu'à +3 (départage, sans promouvoir un mauvais nom)."""
        if score < MAYBE_SCORE:
            return score
        return score + ctx.usage_boost("app", entry.key)

    def _opener(self, entry: AppEntry, ctx: PluginContext) -> Callable[[], Response]:
        def open_app() -> Response:
            # Un raccourci (bureau…) est un fichier de l'utilisateur : ni son nom
            # ni son chemin (cité par le message d'erreur de Windows) dans le journal.
            private = entry.source == "shortcut"
            try:
                self._launch(entry)
            except OSError as exc:
                if private:
                    log.error("Impossible d'ouvrir un raccourci (%s, erreur %s)",
                              type(exc).__name__, getattr(exc, "winerror", None) or exc.errno)
                else:
                    log.exception("Impossible d'ouvrir %s", entry.name)
                return error(ctx.tr("apps.launch_failed", name=entry.name))
            log.info("Appli ouverte : %s", "(raccourci)" if private else entry.name)
            ctx.record_use("app", entry.key)
            return silent()

        return open_app
