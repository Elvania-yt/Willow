"""Plugin Fermer : « ferme Spotify », « ferme la fenêtre », « close Discord ».

Ferme comme la croix de la fenêtre : l'appli peut proposer d'enregistrer, et
rien n'est jamais arrêté de force. Une appli réduite près de l'horloge n'a
pas de fenêtre : Willow le dit au lieu de faire semblant.

« ferme-toi » vise Willow (plugin assistant), « ferme le PC » vise
l'ordinateur (plugin Contrôle du PC, avec confirmation).
"""

from __future__ import annotations

import logging

from willow.plugins.base import (
    Choice,
    IntentSpec,
    Plugin,
    PluginContext,
    Response,
    choices,
    confirm,
    error,
    silent,
)
from willow.plugins.open import MAX_CHOICES, MAYBE_SCORE, SURE_SCORE
from willow.plugins.system import COMPUTER_WORDS
from willow.services import window_control
from willow.services.app_index import app_text, clean_query, score_with_synonyms
from willow.services.window_control import AppWindow

log = logging.getLogger("willow.close")


class ClosePlugin(Plugin):
    id = "close"
    help_key = "help.close"
    intents = (
        IntentSpec(
            "close.window",
            ("ferme la fenêtre", "ferme cette fenêtre", "ferme cette appli",
             "ferme cette application", "ferme la fenêtre active"),
            ("close the window", "close this window", "close this app", "close the current window"),
        ),
        IntentSpec(
            "close.app",
            ("ferme {target}", "fermer {target}", "quitte {target}", "quitter {target}",
             "arrête {target}", "ferme l'appli {target}", "ferme l'application {target}",
             "quitte l'appli {target}", "quitte l'application {target}",
             "arrête l'appli {target}", "ferme le logiciel {target}", "ferme le jeu {target}",
             "quitte le jeu {target}", "ferme la fenêtre {target}"),
            ("close {target}", "quit {target}", "exit {target}", "close the app {target}",
             "close the application {target}", "quit the app {target}",
             "close the program {target}", "close the game {target}", "quit the game {target}"),
            forbidden_words=COMPUTER_WORDS,  # jamais confondu avec l'extinction du PC
        ),
    )

    def __init__(self, backend=window_control):
        self._windows = backend

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        if intent == "close.window":
            windows = self._windows.list_windows(include_minimized=False)
            if not windows:
                return error(ctx.tr("close.no_window"))
            return self._close(windows[:1], ctx)
        return self._close_app(params["target"], ctx)

    def _close_app(self, target: str, ctx: PluginContext) -> Response:
        wanted = clean_query(target)
        if wanted == "willow":
            return silent(app_command="quit")
        apps: dict[str, list[AppWindow]] = {}
        for window in self._windows.list_windows():
            apps.setdefault(window.app, []).append(window)
        scored = [
            (max(score_with_synonyms(wanted, app_text(label))
                 for window in windows for label in window.labels), windows)
            for windows in apps.values()
        ]
        best = max((score for score, _ in scored), default=0)
        if best < MAYBE_SCORE:
            return error(ctx.tr("close.not_open", target=target))
        top = [windows for score, windows in scored if score == best]
        if len(top) > 1:
            return choices(ctx.tr("close.which", target=target), [
                Choice(windows[0].name, lambda w=windows: self._close(w, ctx))
                for windows in top[:MAX_CHOICES]])
        if best < SURE_SCORE:
            return confirm(ctx.tr("close.did_you_mean", target=target, label=top[0][0].name),
                           lambda: self._close(top[0], ctx))
        return self._close(top[0], ctx)

    def _close(self, windows: list[AppWindow], ctx: PluginContext) -> Response:
        try:
            for window in windows:
                self._windows.close_window(window.handle)
        except OSError as exc:
            log.error("Fermeture refusée par Windows (erreur %s)", exc.errno)
            return error(ctx.tr("close.failed", name=windows[0].name))
        log.info("Fermeture demandée (%d fenêtre(s))", len(windows))  # jamais le titre
        return silent()
