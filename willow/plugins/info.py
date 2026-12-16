"""Plugin Infos rapides : heure, date, minuteurs.

Les questions ont toujours une réponse. Un minuteur lancé ne dit rien
(action réussie) et prévient par une notification quand il sonne. Les
minuteurs sont perdus si Willow s'arrête (cahier des charges).
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable

from willow.core.durations import MAX_SECONDS, format_duration, parse_duration
from willow.plugins.base import IntentSpec, Plugin, PluginContext, Response, answer, error, silent
from willow.services.timers import Timer, TimerService

DAYS = {
    "fr": ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"),
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
}
MONTHS = {
    "fr": ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
           "septembre", "octobre", "novembre", "décembre"),
    "en": ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"),
}


def format_time(moment: datetime, language: str) -> str:
    if language == "fr":
        return f"{moment.hour} h {moment.minute:02d}"
    hour = moment.hour % 12 or 12
    return f"{hour}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"


def format_date(moment: datetime, language: str) -> str:
    day = DAYS[language][moment.weekday()]
    month = MONTHS[language][moment.month - 1]
    if language == "fr":
        number = "1er" if moment.day == 1 else str(moment.day)
        return f"{day} {number} {month} {moment.year}"
    return f"{day}, {month} {moment.day}, {moment.year}"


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
            ("minuteur {duration}", "minuteur de {duration}", "mets un minuteur de {duration}",
             "lance un minuteur de {duration}", "démarre un minuteur de {duration}",
             "mets un minuteur {duration}", "lance un minuteur {duration}",
             "un minuteur de {duration}", "préviens-moi dans {duration}"),
            ("set a timer for {duration}", "timer for {duration}", "start a timer for {duration}",
             "{duration} timer", "timer {duration}", "set timer for {duration}",
             "set a {duration} timer", "start a {duration} timer", "a {duration} timer"),
        ),
        IntentSpec(
            "info.timer_ask",
            ("mets un minuteur", "lance un minuteur", "minuteur", "démarre un minuteur"),
            ("set a timer", "start a timer", "timer", "set timer"),
        ),
        IntentSpec(
            "info.timer_status",
            ("combien de temps reste-t-il", "il reste combien de temps", "temps restant",
             "où en est le minuteur", "combien de temps reste le minuteur"),
            ("how much time is left", "how long is left", "time left", "timer status",
             "how much time left on the timer"),
        ),
        IntentSpec(
            "info.timer_cancel",
            ("annule le minuteur", "arrête le minuteur", "supprime le minuteur",
             "stoppe le minuteur", "annule les minuteurs", "arrête les minuteurs"),
            ("cancel the timer", "stop the timer", "cancel timer", "cancel all timers",
             "cancel the timers"),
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
            return answer(ctx.tr("info.time", time=format_time(self._now(), language)))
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
