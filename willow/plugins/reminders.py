"""Plugin Rappels : « rappelle-moi d'appeler Léa à 18h ».

Contrairement aux minuteurs, les rappels sont sauvegardés (SQLite). Un
rappel passé pendant que Willow était fermé s'affiche au démarrage suivant.
Willow répète le moment compris, pour qu'une erreur de lecture se voie.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Callable

from rapidfuzz import fuzz

from willow.brain.normalize import normalize_text
from willow.core.dates import format_when
from willow.core.when import parse_when
from willow.plugins.base import (
    Choice,
    IntentSpec,
    Plugin,
    PluginContext,
    Response,
    answer,
    choices,
    error,
    silent,
)
from willow.services.reminders import Reminder, ReminderChecker, ReminderStore

log = logging.getLogger("willow.reminders")

MISSED_GRACE = timedelta(minutes=1)  # rappel tout juste échu au démarrage : pas « manqué »
MATCH_SCORE = 60
MAX_CHOICES = 9


class RemindersPlugin(Plugin):
    id = "reminders"
    help_key = "help.reminders"
    intents = (
        IntentSpec(
            "reminders.add",
            ("rappelle-moi {text}", "rappelle moi {text}", "fais-moi penser à {text}",
             "fais moi penser à {text}", "n'oublie pas de me rappeler {text}",
             "mets un rappel {text}", "ajoute un rappel {text}", "crée un rappel {text}",
             "programme un rappel {text}", "rappel {text}",
             "réveille-moi à {text}", "mets une alarme à {text}", "mets un réveil à {text}"),
            ("remind me {text}", "set a reminder {text}", "add a reminder {text}",
             "create a reminder {text}", "reminder {text}", "don't let me forget {text}",
             "wake me up at {text}", "set an alarm for {text}"),
            free_text=True,
            private=True,
        ),
        IntentSpec(
            "reminders.ask",
            ("rappelle-moi", "mets un rappel", "ajoute un rappel", "crée un rappel",
             "nouveau rappel", "réveille-moi", "mets une alarme"),
            ("remind me", "set a reminder", "add a reminder", "new reminder",
             "set an alarm"),
        ),
        IntentSpec(
            "reminders.list",
            ("quels sont mes rappels", "mes rappels", "liste mes rappels", "montre mes rappels",
             "affiche mes rappels", "j'ai des rappels", "quels rappels", "liste des rappels"),
            ("my reminders", "list my reminders", "show my reminders", "what are my reminders",
             "show reminders", "list reminders", "do i have reminders"),
        ),
        IntentSpec(
            "reminders.cancel",
            ("annule le rappel", "supprime le rappel", "efface le rappel", "enlève le rappel",
             "annule le rappel {text}", "supprime le rappel {text}", "efface le rappel {text}",
             "annule un rappel", "supprime un rappel", "arrête le rappel"),
            ("cancel the reminder", "delete the reminder", "remove the reminder",
             "stop the reminder",
             "cancel the reminder {text}", "delete the reminder {text}", "cancel a reminder",
             "delete a reminder"),
            private=True,
        ),
        IntentSpec(
            "reminders.cancel_all",
            ("annule tous les rappels", "annule tous mes rappels", "supprime tous les rappels",
             "supprime tous mes rappels", "efface tous mes rappels", "efface tous les rappels"),
            ("cancel all reminders", "cancel all my reminders", "delete all reminders",
             "delete all my reminders", "clear all reminders", "clear my reminders"),
            confirm=True,
            confirm_key="reminders.confirm_cancel_all",
        ),
    )

    def __init__(self, store: ReminderStore | None = None,
                 now: Callable[[], datetime] = datetime.now,
                 checker_interval: float | None = None):
        self._store = store
        self._now = now
        self._checker_interval = checker_interval
        self._checker: ReminderChecker | None = None
        self._ctx: PluginContext | None = None

    @property
    def store(self) -> ReminderStore:
        if self._store is None:
            self._store = ReminderStore()
        return self._store

    # --- Démarrage et vérification ---------------------------------------------

    def start(self, ctx: PluginContext) -> None:
        self._ctx = ctx
        now = self._now()
        due = self.store.take_due(now)
        missed = [r for r in due if r.due < now - MISSED_GRACE]
        on_time = [r for r in due if r.due >= now - MISSED_GRACE]
        if missed:
            log.info("%d rappel(s) manqué(s) pendant l'absence de Willow", len(missed))
            self._notify(missed, now, missed=True)
        if on_time:
            self._notify(on_time, now, missed=False)
        if self._checker_interval != 0:
            self._checker = ReminderChecker(self.check_due, self._checker_interval or 15)
            self._checker.start()

    def stop(self) -> None:
        if self._checker is not None:
            self._checker.stop()
            self._checker = None

    def check_due(self) -> None:
        now = self._now()
        due = self.store.take_due(now)
        if due:
            self._notify(due, now, missed=False)

    def _notify(self, reminders: list[Reminder], now: datetime, missed: bool) -> None:
        ctx = self._ctx
        if ctx is None:
            return
        language = ctx.translator.language
        lines = []
        for r in reminders:
            if missed:
                lines.append(ctx.tr("reminders.missed", task=r.task,
                                    when=format_when(r.due, now, language)))
            else:
                lines.append(ctx.tr("reminders.due", task=r.task))
        ctx.notify("\n".join(lines))

    # --- Commandes ---------------------------------------------------------------

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        self._ctx = ctx
        if intent == "reminders.add":
            return self._add(params["text"], ctx)
        if intent == "reminders.ask":
            return answer(ctx.tr("reminders.need_time"))
        if intent == "reminders.list":
            return self._list(ctx)
        if intent == "reminders.cancel":
            return self._cancel(params.get("text", ""), ctx)
        if intent == "reminders.cancel_all":
            count = self.store.cancel_all()
            return silent() if count else answer(ctx.tr("reminders.none"))
        raise ValueError(f"Intention inconnue : {intent}")

    def _add(self, text: str, ctx: PluginContext) -> Response:
        now = self._now()
        when = parse_when(text, now)
        if when is None:
            return error(ctx.tr("reminders.need_time"))
        if when.past:
            return error(ctx.tr("reminders.past"))
        task = when.task or ctx.tr("reminders.default_task")
        reminder = self.store.add(task, when.due, now)
        log.info("Rappel ajouté (n°%d)", reminder.id)  # jamais le texte : il est privé
        return answer(ctx.tr("reminders.added", task=task,
                             when=format_when(when.due, now, ctx.translator.language)))

    def _label(self, reminder: Reminder, now: datetime, ctx: PluginContext) -> str:
        return f"{reminder.task} — {format_when(reminder.due, now, ctx.translator.language)}"

    def _list(self, ctx: PluginContext) -> Response:
        pending = self.store.pending()
        if not pending:
            return answer(ctx.tr("reminders.none"))
        now = self._now()
        lines = [ctx.tr("reminders.list_header")]
        lines += [f"• {self._label(r, now, ctx)}" for r in pending]
        return answer("\n".join(lines))

    def _cancel(self, query: str, ctx: PluginContext) -> Response:
        pending = self.store.pending()
        if not pending:
            return answer(ctx.tr("reminders.none"))
        if query:
            target = normalize_text(query)
            scored = [(fuzz.token_set_ratio(target, normalize_text(r.task)), r) for r in pending]
            scored = [(s, r) for s, r in scored if s >= MATCH_SCORE]
            if not scored:
                return error(ctx.tr("reminders.not_found", text=query))
            best = max(s for s, _ in scored)
            pending = [r for s, r in scored if s == best]
        if len(pending) == 1:
            self.store.cancel(pending[0].id)
            return silent()
        now = self._now()
        options = [Choice(self._label(r, now, ctx), lambda r=r: self._cancel_one(r))
                   for r in pending[:MAX_CHOICES]]
        return choices(ctx.tr("reminders.which"), options)

    def _cancel_one(self, reminder: Reminder) -> Response:
        self.store.cancel(reminder.id)
        return silent()
