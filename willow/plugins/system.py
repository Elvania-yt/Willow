"""Plugin Contrôle du PC : volume, luminosité, verrouiller, éteindre, redémarrer.

Éteindre, redémarrer et verrouiller demandent toujours une confirmation
(confirm=True : le répartiteur pose la question avant d'exécuter).

Règle du cahier des charges : sans objet explicite (« ordinateur », « PC »…),
« éteins » vise Willow. Les formulations d'extinction ci-dessous ont donc
toutes un objet.
"""

from __future__ import annotations

import logging

from willow.core.numbers import parse_level
from willow.plugins.base import IntentSpec, Plugin, PluginContext, Response, answer, error, silent
from willow.services import system_control
from willow.services.system_control import BrightnessUnavailable

log = logging.getLogger("willow.system")

STEP = 10  # points de volume ou de luminosité par « monte » / « baisse »

# Mots qui désignent l'ordinateur : obligatoires pour l'éteindre ou le redémarrer.
COMPUTER_WORDS = frozenset({"ordinateur", "ordi", "pc", "computer", "machine"})


class SystemPlugin(Plugin):
    id = "system"
    help_key = "help.system"
    intents = (
        IntentSpec(
            "system.volume_up",
            ("monte le son", "monte le volume", "augmente le son", "augmente le volume",
             "plus fort", "mets plus fort", "son plus fort"),
            ("volume up", "turn it up", "turn the volume up", "turn up the volume", "louder",
             "increase the volume", "raise the volume"),
        ),
        IntentSpec(
            "system.volume_down",
            ("baisse le son", "baisse le volume", "diminue le son", "diminue le volume",
             "moins fort", "mets moins fort", "son moins fort"),
            ("volume down", "turn it down", "turn the volume down", "turn down the volume",
             "quieter", "lower the volume", "decrease the volume"),
        ),
        IntentSpec(
            "system.volume_set",
            ("volume à {level}", "mets le volume à {level}", "son à {level}",
             "mets le son à {level}", "règle le volume à {level}"),
            ("volume {level}", "set the volume to {level}", "set volume to {level}",
             "volume to {level}", "volume at {level}"),
        ),
        IntentSpec(
            "system.volume_get",
            ("quel est le volume", "le volume est à combien", "à combien est le volume"),
            ("what is the volume", "what's the volume", "what volume is it"),
        ),
        IntentSpec(
            "system.mute",
            ("coupe le son", "mets en sourdine", "mets le son en sourdine", "sourdine", "mute"),
            ("mute", "mute the sound", "mute the volume", "mute sound"),
        ),
        IntentSpec(
            "system.unmute",
            ("remets le son", "réactive le son", "enlève la sourdine", "active le son",
             "rallume le son"),
            ("unmute", "sound on", "turn the sound back on", "unmute the sound"),
        ),
        IntentSpec(
            "system.brightness_set",
            ("luminosité à {level}", "mets la luminosité à {level}",
             "règle la luminosité à {level}"),
            ("brightness {level}", "set brightness to {level}", "set the brightness to {level}",
             "brightness to {level}", "brightness at {level}"),
        ),
        IntentSpec(
            "system.brightness_up",
            ("augmente la luminosité", "monte la luminosité", "plus lumineux",
             "plus de luminosité"),
            ("brightness up", "increase brightness", "increase the brightness", "brighter",
             "turn up the brightness"),
        ),
        IntentSpec(
            "system.brightness_down",
            ("baisse la luminosité", "diminue la luminosité", "moins lumineux",
             "moins de luminosité"),
            ("brightness down", "decrease brightness", "lower the brightness", "dimmer",
             "turn down the brightness"),
        ),
        IntentSpec(
            "system.lock",
            ("verrouille", "verrouiller", "verrouille l'ordinateur", "verrouille le pc",
             "verrouille l'ordi", "verrouille la session", "verrouille l'écran"),
            ("lock", "lock the computer", "lock my computer", "lock the pc", "lock my pc",
             "lock the screen"),
            confirm=True,
            confirm_key="system.confirm_lock",
        ),
        IntentSpec(
            "system.shutdown",
            ("éteins l'ordinateur", "éteins le pc", "éteins l'ordi", "éteindre l'ordinateur",
             "arrête l'ordinateur", "arrête le pc", "éteins la machine"),
            ("shut down the computer", "shutdown the computer", "shut down my computer",
             "shut down the pc", "turn off the computer", "turn off my computer",
             "turn off the pc", "power off the computer"),
            confirm=True,
            confirm_key="system.confirm_shutdown",
            required_words=COMPUTER_WORDS,
        ),
        IntentSpec(
            "system.restart",
            ("redémarre l'ordinateur", "redémarre le pc", "redémarre l'ordi",
             "redémarrer l'ordinateur", "relance l'ordinateur", "relance le pc"),
            ("restart the computer", "restart my computer", "restart the pc", "reboot",
             "reboot the computer", "reboot the pc"),
            confirm=True,
            confirm_key="system.confirm_restart",
            required_words=COMPUTER_WORDS | {"reboot"},
        ),
    )

    def __init__(self, backend=system_control):
        self._sys = backend

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        action = intent.removeprefix("system.")
        if action.startswith("volume") or action in ("mute", "unmute"):
            return self._volume(action, params, ctx)
        if action.startswith("brightness"):
            return self._brightness(action, params, ctx)
        power = {
            "lock": self._sys.lock_workstation,
            "shutdown": self._sys.shutdown_computer,
            "restart": self._sys.restart_computer,
        }[action]
        try:
            power()
        except Exception:
            log.exception("Action %s refusée par Windows", action)
            return error(ctx.tr("system.power_failed"))
        log.info("Action système : %s", action)
        return silent()

    def _volume(self, action: str, params: dict[str, str], ctx: PluginContext) -> Response:
        try:
            if action == "volume_get":
                if self._sys.is_muted():
                    return answer(ctx.tr("system.volume_is_muted", level=self._sys.get_volume()))
                return answer(ctx.tr("system.volume_is", level=self._sys.get_volume()))
            if action == "mute":
                self._sys.set_mute(True)
            elif action == "unmute":
                self._sys.set_mute(False)
            elif action == "volume_set":
                level = parse_level(params["level"])
                if level is None:
                    return error(ctx.tr("system.bad_level", text=params["level"]))
                self._sys.set_volume(level)
            else:
                step = STEP if action == "volume_up" else -STEP
                self._sys.set_volume(max(0, min(100, self._sys.get_volume() + step)))
        except Exception:
            log.exception("Réglage du volume impossible")
            return error(ctx.tr("system.volume_failed"))
        return silent()

    def _brightness(self, action: str, params: dict[str, str], ctx: PluginContext) -> Response:
        try:
            if action == "brightness_set":
                level = parse_level(params["level"])
                if level is None:
                    return error(ctx.tr("system.bad_level", text=params["level"]))
            else:
                step = STEP if action == "brightness_up" else -STEP
                level = max(0, min(100, self._sys.get_brightness() + step))
            self._sys.set_brightness(level)
        except BrightnessUnavailable:
            log.warning("Luminosité non réglable sur cet écran")
            return error(ctx.tr("system.brightness_unavailable"))
        return silent()
