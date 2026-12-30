"""Plugin Infos rapides : heure, date, minuteurs.

Les questions ont toujours une réponse. Un minuteur lancé ne dit rien
(action réussie) et prévient par une notification quand il sonne. Les
minuteurs sont perdus si Willow s'arrête (cahier des charges).
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable

from willow.core.dates import format_date, format_time_long
from willow.core.durations import MAX_SECONDS, format_duration, parse_duration
from willow.plugins.base import IntentSpec, Plugin, PluginContext, Response, answer, error, silent
from willow.services.timers import Timer, TimerService


# « minuteur » a plusieurs noms : chaque verbe marche avec chacun.
_TIMERS_FR = ("un minuteur", "un timer", "une minuterie", "un chrono", "un compte à rebours")
_START_FR = ("mets", "mets-moi", "lance", "lance-moi", "démarre", "règle", "programme", "fais")
_STOP_FR = ("annule", "arrête", "supprime", "stoppe", "coupe", "éteins")


class InfoPlugin(Plugin):
    id = "info"
    help_key = "help.info"
    intents = (
        IntentSpec(
            "info.time",
            ("quelle heure est-il", "il est quelle heure", "quelle heure", "l'heure",
             "donne-moi l'heure", "dis-moi l'heure", "quelle heure il est", "c'est quelle heure"),
            ("what time is it", "what's the time", "time", "tell me the time",
             "what is the time"),
        ),
        IntentSpec(
            "info.date",
            ("quel jour sommes-nous", "on est quel jour", "quelle est la date", "quelle date",
             "la date", "quel jour on est", "quel jour est-on", "c'est quel jour", "quel jour", "on est le combien",
             "le combien sommes-nous", "quelle date sommes-nous", "on est quelle date",
             "quelle est la date d'aujourd'hui", "date du jour"),
            ("what day is it", "what's the date", "what's the date today", "what is the date today",
             "what is the date", "what's today's date",
             "date", "today's date", "what day is today", "what's the day today"),
        ),
        IntentSpec(
            "info.timer_start",
            (*(f"{timer} de {{duration}}" for timer in _TIMERS_FR),
             *(f"{verb} {timer} de {{duration}}" for verb in _START_FR for timer in _TIMERS_FR),
             "préviens-moi dans {duration}", "réveille-moi dans {duration}"),
            ("set a timer for {duration}", "timer for {duration}", "start a timer for {duration}",
             "{duration} timer", "timer {duration}", "set timer for {duration}",
             "set a {duration} timer", "start a {duration} timer", "a {duration} timer",
             "set a countdown for {duration}", "wake me up in {duration}"),
        ),
        IntentSpec(
            "info.timer_ask",
            (*(timer for timer in _TIMERS_FR),
             *(f"{verb} {timer}" for verb in _START_FR for timer in _TIMERS_FR)),
            ("set a timer", "start a timer", "timer", "set timer"),
        ),
        IntentSpec(
            "info.timer_status",
            ("combien de temps reste-t-il", "il reste combien de temps", "temps restant",
             "où en est le minuteur", "combien de temps reste le minuteur",
             "combien de temps il reste", "il reste combien au minuteur"),
            ("how much time is left", "how long is left", "time left", "timer status",
             "how much time left on the timer"),
        ),
        IntentSpec(
            "info.timer_cancel",
            (*(f"{verb} {timer}" for verb in _STOP_FR for timer in _TIMERS_FR),
             "annule les minuteurs", "arrête les minuteurs"),
            ("cancel the timer", "stop the timer", "cancel timer", "cancel all timers",
             "cancel the timers", "turn off the timer", "shut down the timer"),
        ),
    )

    def __init__(self, now: Callable[[], datetime] = datetime.now,
                 timers: TimerService | None = None):
        self._now = now
        self.timers = timers or TimerService()
        self._ctx: PluginContext | None = None
        self.timers.on_done = self._timer_done

    def start(self, ctx: PluginContext) -> None:
        self._ctx = ctx

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        self._ctx = ctx
        language = ctx.translator.language
        if intent == "info.time":
            return answer(ctx.tr("info.time", time=format_time_long(self._now(), language)))
        if intent == "info.date":
            return answer(ctx.tr("info.date", date=format_date(self._now(), language)))
        if intent == "info.timer_ask":
            return answer(ctx.tr("info.timer_need_duration"))
        if intent == "info.timer_start":
            seconds = parse_duration(params["duration"])
            if seconds is None:
                return error(ctx.tr("info.timer_bad_duration", text=params["duration"]))
            if seconds > MAX_SECONDS:
                return error(ctx.tr("info.timer_too_long"))
            self.timers.start(seconds)
            return silent()
        if intent == "info.timer_status":
            active = self.timers.active()
            if not active:
                return answer(ctx.tr("info.no_timer"))
            now = self.timers.now()
            parts = [format_duration(t.remaining(now), language) for t in active]
            return answer(ctx.tr("info.timer_remaining", remaining=", ".join(parts)))
        if intent == "info.timer_cancel":
            if self.timers.cancel_all() == 0:
                return answer(ctx.tr("info.no_timer"))
            return silent()
        raise ValueError(f"Intention inconnue : {intent}")

    def _timer_done(self, timer: Timer) -> None:
        ctx = self._ctx
        if ctx is not None:
            duration = format_duration(timer.seconds, ctx.translator.language)
            ctx.notify(ctx.tr("info.timer_done", duration=duration))
