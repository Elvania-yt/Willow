"""Plugin Attendre et cliquer : « attends que Steam soit prêt », « clique sur Jouer
dans Minecraft Launcher ».

Surtout utile dans une routine ou après « puis ». Un bouton d'achat, de paiement ou
de suppression n'est jamais activé.
"""

from __future__ import annotations

import logging

from willow.brain.normalize import normalize_text
from willow.core.durations import parse_duration
from willow.plugins.base import IntentSpec, Plugin, PluginContext, Response, error, silent
from willow.services.app_control import AppControl, Outcome

log = logging.getLogger("willow.control")

READY_TIMEOUT = 60  # secondes laissées à une appli pour s'ouvrir
CLICK_TIMEOUT = 15  # secondes laissées à un bouton pour apparaître
MAX_PAUSE = 60  # « attends 10 secondes » : comme une attente de routine

# Même bouton, selon la langue de l'appli.
SAME_BUTTON = (("jouer", "play"), ("lancer", "launch"))
# Boutons que Willow n'active jamais.
RISKY_WORDS = frozenset({
    "acheter", "achat", "payer", "paiement", "commander", "abonner", "supprimer", "effacer",
    "vider", "desinstaller", "formater", "reinitialiser",
    "buy", "purchase", "pay", "payment", "order", "checkout", "subscribe", "delete", "erase",
    "remove", "uninstall", "format", "reset",
})


class ControlPlugin(Plugin):
    id = "control"
    help_key = "help.control"
    intents = (
        IntentSpec(
            "control.wait",
            ("attends {app}", "attendre {app}", "attends que {app} soit prêt",
             "attends que {app} soit prête", "attends que {app} soit ouvert",
             "attends que {app} soit ouverte", "attends que {app} soit lancé"),
            ("wait for {app}", "wait {app}", "wait until {app} is ready",
             "wait until {app} is open", "wait for {app} to be ready"),
        ),
        IntentSpec(
            "control.click",
            ("clique sur {button} dans {app}", "clique sur le bouton {button} dans {app}",
             "appuie sur {button} dans {app}", "appuie sur le bouton {button} dans {app}",
             "clique sur {button}", "clique sur le bouton {button}", "appuie sur {button}",
             "appuie sur le bouton {button}"),
            ("click {button} in {app}", "click on {button} in {app}", "press {button} in {app}",
             "click the button {button} in {app}", "click {button}", "click on {button}",
             "press {button}", "click the button {button}"),
        ),
    )

    def __init__(self, control: AppControl | None = None):
        self._control = control or AppControl()

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        if intent == "control.wait":
            return self._wait(params["app"], ctx)
        return self._click(params["button"], params.get("app"), ctx)

    def _wait(self, app: str, ctx: PluginContext) -> Response:
        seconds = parse_duration(app)
        if seconds:
            ctx.pause(min(seconds, MAX_PAUSE))
            return silent()
        outcome = self._control.wait_ready(app, READY_TIMEOUT, ctx.pause)
        log.info("Attente d'une appli : %s", outcome.value)
        if outcome in (Outcome.DONE, Outcome.STOPPED):
            return silent()
        return error(ctx.tr("control.wait_failed", app=app, seconds=READY_TIMEOUT))

    def _click(self, button: str, app: str | None, ctx: PluginContext) -> Response:
        name = normalize_text(button)
        if RISKY_WORDS & set(name.split()):
            return error(ctx.tr("control.risky", button=button))
        names = next((group for group in SAME_BUTTON if name in group), (button,))
        outcome = self._control.click(app, names, CLICK_TIMEOUT, ctx.pause)
        log.info("Clic demandé : %s", outcome.value)  # ni le bouton, ni l'appli
        if outcome in (Outcome.DONE, Outcome.STOPPED):
            return silent()
        return error(ctx.tr(f"control.{outcome.value}", button=button,
                            app=app or ctx.tr("control.top_window")))
