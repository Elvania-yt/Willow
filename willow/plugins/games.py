"""Plugin Jeux : « lance Minecraft », quand le launcher demande encore un clic.

Une recette dit quel launcher ouvrir et quel bouton activer. Elle ne sert que si
le launcher est installé, et après une appli qui porte exactement le nom du jeu :
un raccourci direct (Steam, Epic…) est plus sûr qu'un clic.

Ajouter une recette : vérifier d'abord le launcher avec tools/inspect_app.py.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

from willow.plugins.base import OpenMatch, Plugin, PluginContext, Response, ResponseKind, error, silent
from willow.plugins.open import PERFECT_SCORE
from willow.services.app_control import AppControl, Outcome
from willow.services.app_index import AppEntry, app_text, clean_query

log = logging.getLogger("willow.games")

LAUNCHER_TIMEOUT = 120  # secondes : démarrage du launcher et petite mise à jour


@dataclass(frozen=True)
class Recipe:
    game: str
    names: tuple[str, ...]  # façons de demander le jeu (formes normalisées)
    launcher: str  # nom du launcher dans le menu Démarrer
    buttons: tuple[str, ...]  # noms du bouton, selon la langue du launcher


RECIPES = (
    Recipe("Minecraft", ("minecraft", "minecraft java"), "Minecraft Launcher", ("Jouer", "Play")),
)


class GamesPlugin(Plugin):
    id = "games"

    def __init__(self, control: AppControl | None = None, recipes: tuple[Recipe, ...] = RECIPES):
        self._control = control or AppControl()
        self._recipes = recipes

    def resolve_open(self, target: str, ctx: PluginContext) -> list[OpenMatch]:
        wanted = clean_query(target)
        apps = ctx.plugin("apps")
        recipe = next((r for r in self._recipes if wanted in r.names), None)
        if recipe is None or apps is None:
            return []
        launcher = next((entry for entry in apps.index.entries()
                         if entry.key == app_text(recipe.launcher)), None)
        if launcher is None:
            return []
        return [OpenMatch(recipe.game, PERFECT_SCORE, self._player(recipe, launcher, apps, ctx))]

    def _player(self, recipe: Recipe, launcher: AppEntry, apps,
                ctx: PluginContext) -> Callable[[], Response]:
        def play() -> Response:
            if self._control.find(recipe.launcher) is None:
                opened = apps.open_entry(launcher, ctx)
                if opened.kind is not ResponseKind.SILENT:
                    return opened
            outcome = self._control.click(recipe.launcher, recipe.buttons, LAUNCHER_TIMEOUT,
                                          ctx.pause)
            log.info("Jeu lancé par une recette : %s", outcome.value)
            if outcome in (Outcome.DONE, Outcome.STOPPED):
                return silent()
            return error(ctx.tr("games.not_started", game=recipe.game, launcher=recipe.launcher))

        return play
