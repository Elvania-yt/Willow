"""Plugin Contrôle du PC : volume, luminosité, verrouiller, éteindre, redémarrer.

Éteindre, redémarrer et verrouiller demandent toujours une confirmation
(confirm=True : le répartiteur pose la question avant d'exécuter).

Règle du cahier des charges : sans objet explicite (« ordinateur », « PC »…),
« éteins » vise Willow. Les formulations d'extinction ci-dessous ont donc
toutes un objet.
"""

from __future__ import annotations

import logging

from willow.core.numbers import parse_level, parse_number
from willow.plugins.base import IntentSpec, Plugin, PluginContext, Response, answer, error, silent
from willow.services import system_control
from willow.services.system_control import BrightnessUnavailable

log = logging.getLogger("willow.system")

STEP = 10  # points de volume ou de luminosité par « monte » / « baisse »

# Mots qui désignent l'ordinateur : obligatoires pour l'éteindre ou le redémarrer.
COMPUTER_WORDS = frozenset({"ordinateur", "ordi", "pc", "computer", "machine"})
# « le son du micro » ne règle jamais les haut-parleurs.
MIC_WORDS = frozenset({"micro", "micros", "microphone", "microphones", "mic"})


class SystemPlugin(Plugin):
    id = "system"
    help_key = "help.system"
    intents = (
        # « à 80 » règle le niveau, « de 20 » ajoute ou retire. Sans petit mot
        # (« monte le son 80 »), l'ordre de déclaration choisit : le niveau.
        IntentSpec(
            "system.volume_set",
            ("volume à {level}", "mets le volume à {level}", "son à {level}",
             "mets le son à {level}", "règle le volume à {level}", "règle le son à {level}",
             "monte le son à {level}", "monte le volume à {level}", "augmente le son à {level}",
             "augmente le volume à {level}", "baisse le son à {level}",
             "baisse le volume à {level}", "diminue le son à {level}",
             "diminue le volume à {level}"),
            ("volume {level}", "set the volume to {level}", "set volume to {level}",
             "volume to {level}", "volume at {level}", "turn the volume up to {level}",
             "turn the volume down to {level}", "turn up the volume to {level}",
             "turn down the volume to {level}", "raise the volume to {level}",
             "lower the volume to {level}", "{level} volume"),
            forbidden_words=MIC_WORDS,
        ),
        IntentSpec(
            "system.volume_up",
            ("monte le son", "monte le volume", "augmente le son", "augmente le volume",
             "plus fort", "mets plus fort", "son plus fort", "mets le son plus fort",
             "mets la musique plus fort", "monte un peu le son", "monte le son un peu",
             "monte un peu le volume", "augmente un peu le son", "pas assez fort",
             "c'est pas assez fort", "le son est trop bas", "monte le son de {step}",
             "monte le volume de {step}", "augmente le son de {step}",
             "augmente le volume de {step}"),
            ("volume up", "turn it up", "turn the volume up", "turn up the volume", "louder",
             "increase the volume", "raise the volume", "make it louder",
             "turn the volume up by {step}", "turn up the volume by {step}",
             "increase the volume by {step}", "raise the volume by {step}"),
            forbidden_words=MIC_WORDS,
        ),
        IntentSpec(
            "system.volume_down",
            ("baisse le son", "baisse le volume", "diminue le son", "diminue le volume",
             "moins fort", "mets moins fort", "son moins fort", "mets le son moins fort",
             "mets la musique moins fort", "baisse un peu le son", "baisse le son un peu",
             "baisse un peu le volume", "diminue un peu le son", "trop fort", "c'est trop fort",
             "le son est trop fort", "baisse le son de {step}", "baisse le volume de {step}",
             "diminue le son de {step}", "diminue le volume de {step}"),
            ("volume down", "turn it down", "turn the volume down", "turn down the volume",
             "quieter", "lower the volume", "decrease the volume", "too loud", "it's too loud",
             "turn the volume down by {step}", "turn down the volume by {step}",
             "decrease the volume by {step}", "lower the volume by {step}"),
            forbidden_words=MIC_WORDS,
        ),
        IntentSpec(
            "system.volume_get",
            ("quel est le volume", "le volume est à combien", "à combien est le volume"),
            ("what is the volume", "what's the volume", "what volume is it"),
            forbidden_words=MIC_WORDS,
        ),
        IntentSpec(
            "system.mute",
            ("coupe le son", "mets en sourdine", "mets le son en sourdine", "sourdine", "mute"),
            ("mute", "mute the sound", "mute the volume", "mute sound"),
            forbidden_words=MIC_WORDS,
        ),
        IntentSpec(
            "system.unmute",
            ("remets le son", "réactive le son", "enlève la sourdine", "active le son",
             "rallume le son"),
            ("unmute", "sound on", "turn the sound back on", "unmute the sound"),
            forbidden_words=MIC_WORDS,
        ),
        # Le micro se règle dans Windows : Willow dit où, sans toucher au son.
        IntentSpec(
            "system.microphone",
            ("volume du micro", "son du micro", "mets le micro à {level}",
             "mets le son du micro à {level}", "mets le volume du micro à {level}",
             "règle le micro", "règle le micro à {level}", "monte le micro", "baisse le micro",
             "monte le son du micro", "baisse le son du micro", "augmente le micro"),
            ("microphone volume", "mic volume", "set the mic to {level}",
             "set the microphone to {level}", "set the mic volume to {level}",
             "turn up the mic", "turn down the mic", "turn up the microphone"),
        ),
        IntentSpec(
            "system.brightness_set",
            ("luminosité à {level}", "mets la luminosité à {level}",
             "règle la luminosité à {level}", "monte la luminosité à {level}",
             "augmente la luminosité à {level}", "baisse la luminosité à {level}",
             "diminue la luminosité à {level}"),
            ("brightness {level}", "set brightness to {level}", "set the brightness to {level}",
             "brightness to {level}", "brightness at {level}", "turn the brightness up to {level}",
             "turn the brightness down to {level}", "raise the brightness to {level}",
             "lower the brightness to {level}"),
        ),
        IntentSpec(
            "system.brightness_up",
            ("augmente la luminosité", "monte la luminosité", "plus lumineux",
             "plus de luminosité", "monte un peu la luminosité", "augmente un peu la luminosité",
             "monte la luminosité de {step}", "augmente la luminosité de {step}"),
            ("brightness up", "increase brightness", "increase the brightness", "brighter",
             "turn up the brightness", "turn the brightness up",
             "increase the brightness by {step}", "raise the brightness by {step}"),
        ),
        IntentSpec(
            "system.brightness_down",
            ("baisse la luminosité", "diminue la luminosité", "moins lumineux",
             "moins de luminosité", "baisse un peu la luminosité", "diminue un peu la luminosité",
             "baisse la luminosité de {step}", "diminue la luminosité de {step}"),
            ("brightness down", "decrease brightness", "lower the brightness", "dimmer",
             "turn down the brightness", "turn the brightness down",
             "decrease the brightness by {step}", "lower the brightness by {step}"),
        ),
        IntentSpec(
            "system.lock",
            ("verrouille", "verrouiller", "verrouille l'ordinateur", "verrouille le pc",
             "verrouille l'ordi", "verrouille la session", "verrouille l'écran",
             "verrouille mon ordinateur", "verrouille mon pc", "verrouille mon ordi",
             "verrouille ma session"),
            ("lock", "lock the computer", "lock my computer", "lock the pc", "lock my pc",
             "lock the screen"),
            confirm=True,
            confirm_key="system.confirm_lock",
        ),
        IntentSpec(
            "system.shutdown",
            ("éteins l'ordinateur", "éteins le pc", "éteins l'ordi", "éteindre l'ordinateur",
             "arrête l'ordinateur", "arrête le pc", "éteins la machine",
             "éteins mon ordinateur", "éteins mon pc", "éteins mon ordi", "arrête l'ordi",
             "arrête mon ordinateur", "arrête mon pc", "arrête mon ordi", "coupe l'ordinateur",
             "coupe le pc", "coupe mon pc", "ferme l'ordinateur", "ferme le pc", "ferme mon pc"),
            ("shut down the computer", "shutdown the computer", "shut down my computer",
             "shut down the pc", "turn off the computer", "turn off my computer",
             "turn off the pc", "power off the computer", "turn off my pc", "shut down my pc",
             "turn the computer off", "turn my computer off", "shut the computer down"),
            confirm=True,
            confirm_key="system.confirm_shutdown",
            required_words=COMPUTER_WORDS,
        ),
        IntentSpec(
            "system.restart",
            ("redémarre l'ordinateur", "redémarre le pc", "redémarre l'ordi",
             "redémarrer l'ordinateur", "relance l'ordinateur", "relance le pc",
             "redémarre mon ordinateur", "redémarre mon pc", "redémarre mon ordi",
             "relance mon pc"),
            ("restart the computer", "restart my computer", "restart the pc", "reboot",
             "reboot the computer", "reboot the pc", "restart my pc", "reboot my computer",
             "reboot my pc"),
            confirm=True,
            confirm_key="system.confirm_restart",
            required_words=COMPUTER_WORDS | {"reboot"},
        ),
    )

    def __init__(self, backend=system_control):
        self._sys = backend

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        action = intent.removeprefix("system.")
        if action == "microphone":
            return answer(ctx.tr("system.microphone"))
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

    @staticmethod
    def _step(params: dict[str, str]) -> int:
        """« de 20 » → 20 ; sans nombre lisible (« un peu »), le pas habituel."""
        value = parse_number(params.get("step", ""))
        return STEP if value is None else round(min(100, value))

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
                step = self._step(params) if action == "volume_up" else -self._step(params)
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
                step = self._step(params) if action == "brightness_up" else -self._step(params)
                level = max(0, min(100, self._sys.get_brightness() + step))
            self._sys.set_brightness(level)
        except BrightnessUnavailable:
            log.warning("Luminosité non réglable sur cet écran")
            return error(ctx.tr("system.brightness_unavailable"))
        return silent()
