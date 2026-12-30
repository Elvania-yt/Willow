"""Plugin Infos rapides : heure, date, minuteurs (horloge et minuteries factices)."""

from datetime import datetime

import pytest

from willow.core.dates import format_date, format_time, format_time_long
from willow.core.dispatcher import Dispatcher
from willow.core.durations import format_duration, parse_duration
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.plugins import create_plugins
from willow.plugins.base import PluginContext, ResponseKind
from willow.plugins.info import InfoPlugin
from willow.services.timers import TimerService


@pytest.mark.parametrize(
    "text, seconds",
    [
        ("10 minutes", 600), ("10 min", 600), ("10min", 600), ("5 mn", 300), ("90 secondes", 90),
        ("1h30", 5400), ("1 h 30", 5400), ("1 heure 30", 5400), ("2h", 7200),
        ("une heure", 3600), ("une heure et demie", 5400), ("une demi-heure", 1800),
        ("un quart d'heure", 900), ("trois quarts d'heure", 2700), ("deux heures et quart", 8100),
        ("vingt-cinq minutes", 1500), ("quatre-vingt-dix secondes", 90),
        ("10 minutes et 30 secondes", 630), ("1,5 heure", 5400), ("1.5 hours", 5400),
        ("2 hours and 15 minutes", 8100), ("half an hour", 1800), ("an hour and a half", 5400),
        ("a minute", 60), ("hour", 3600), ("10", 600), ("dix", 600),
        ("pizza", None), ("", None), ("0 minute", None), ("h", None),
    ],
)
def test_parse_duration(text, seconds):
    assert parse_duration(text) == seconds


@pytest.mark.parametrize(
    "seconds, fr, en",
    [
        (45, "45 secondes", "45 seconds"), (1, "1 seconde", "1 second"),
        (60, "1 minute", "1 minute"), (600, "10 minutes", "10 minutes"),
        (90, "1 min 30 s", "1 min 30 s"), (3600, "1 heure", "1 hour"),
        (7200, "2 heures", "2 hours"), (5400, "1 h 30", "1 h 30 min"),
    ],
)
def test_format_duration(seconds, fr, en):
    assert format_duration(seconds, "fr") == fr
    assert format_duration(seconds, "en") == en


def test_format_time_and_date():
    moment = datetime(2026, 12, 15, 18, 5)
    assert format_time(moment, "fr") == "18 h 05"
    assert format_time(moment, "en") == "6:05 PM"
    assert format_time(datetime(2026, 1, 1, 0, 7), "en") == "12:07 AM"
    assert format_time(datetime(2026, 1, 1, 12, 0), "en") == "12:00 PM"
    assert format_time_long(moment, "fr") == "18 heures 05"
    assert format_time_long(datetime(2026, 1, 1, 14, 0), "fr") == "14 heures"
    assert format_time_long(datetime(2026, 1, 1, 1, 30), "fr") == "1 heure 30"
    assert format_time_long(datetime(2026, 1, 1, 0, 7), "fr") == "0 heure 07"
    assert format_time_long(moment, "en") == "6:05 PM"
    assert format_date(moment, "fr") == "mardi 15 décembre 2026"
    assert format_date(moment, "en") == "Tuesday, December 15, 2026"
    assert format_date(datetime(2026, 8, 1), "fr") == "samedi 1er août 2026"


class FakeScheduler:
    """Remplace threading.Timer : on déclenche les minuteurs à la main."""

    def __init__(self):
        self.pending = []

    def __call__(self, seconds, callback):
        handle = FakeHandle(seconds, callback)
        self.pending.append(handle)
        return handle

    def fire_all(self):
        for handle in list(self.pending):
            if not handle.cancelled:
                handle.callback()
        self.pending.clear()


class FakeHandle:
    def __init__(self, seconds, callback):
        self.seconds, self.callback, self.cancelled = seconds, callback, False

    def cancel(self):
        self.cancelled = True


@pytest.fixture
def env():
    clock = [1000.0]
    scheduler = FakeScheduler()
    timers = TimerService(scheduler=scheduler, clock=lambda: clock[0])
    info = InfoPlugin(now=lambda: datetime(2026, 12, 15, 18, 5), timers=timers)
    plugins = [info if p.id == "info" else p for p in create_plugins()]
    for p in plugins:  # pas d'index d'applis réel ni de navigateur
        if p.id == "apps":
            p.index._builder = lambda: []
            p._launch = lambda e: None
        if p.id == "web":
            p._open_url = lambda url: None
    notes = []
    ctx = PluginContext(Settings.load(settings_path()), Translator("fr"), notifier=notes.append)
    dispatcher = Dispatcher(plugins, ctx)
    for p in plugins:
        p.start(ctx)
    return dispatcher, scheduler, clock, notes, ctx


def test_time_and_date(env):
    dispatcher, *_ = env
    assert dispatcher.handle("quelle heure est-il ?").text == "Il est 18 heures 05."
    assert dispatcher.handle("on est quel jour").text == "Nous sommes le mardi 15 décembre 2026."


def test_time_in_english(env):
    dispatcher, *_, ctx = env
    ctx.translator = Translator("en")
    assert dispatcher.handle("what time is it").text == "It's 6:05 PM."
    assert dispatcher.handle("what's the date").text == "Today is Tuesday, December 15, 2026."


def test_timer_is_silent_then_notifies(env):
    dispatcher, scheduler, clock, notes, _ = env
    response = dispatcher.handle("minuteur 10 minutes")
    assert response.kind == ResponseKind.SILENT
    assert [h.seconds for h in scheduler.pending] == [600]
    assert notes == []
    scheduler.fire_all()
    assert len(notes) == 1 and "10 minutes" in notes[0]
    assert dispatcher.handle("combien de temps il reste").text == "Aucun minuteur en cours."


def test_timer_status_shows_remaining(env):
    dispatcher, scheduler, clock, notes, _ = env
    dispatcher.handle("minuteur de 10 minutes")
    dispatcher.handle("lance un minuteur d'une heure et demie")
    clock[0] += 120
    text = dispatcher.handle("combien de temps reste-t-il").text
    assert text == "Temps restant : 8 minutes, 1 h 28."


def test_cancel_timer_prevents_notification(env):
    dispatcher, scheduler, clock, notes, _ = env
    dispatcher.handle("minuteur 5 min")
    assert dispatcher.handle("annule le minuteur").kind == ResponseKind.SILENT
    scheduler.fire_all()
    assert notes == []
    assert dispatcher.handle("annule le minuteur").text == "Aucun minuteur en cours."


def test_timer_without_duration_asks(env):
    dispatcher, scheduler, *_ = env
    response = dispatcher.handle("mets un minuteur")
    assert response.kind == ResponseKind.ANSWER and "minuteur 10 minutes" in response.text
    assert scheduler.pending == []


@pytest.mark.parametrize("command", ["minuteur pizza", "minuteur de 30 heures"])
def test_bad_or_too_long_duration_is_an_error(env, command):
    dispatcher, scheduler, *_ = env
    assert dispatcher.handle(command).kind == ResponseKind.ERROR
    assert scheduler.pending == []


def test_decimal_duration_through_the_brain(env):
    dispatcher, scheduler, *_ = env
    dispatcher.handle("minuteur 1,5 heure")
    assert [h.seconds for h in scheduler.pending] == [5400]


def test_notify_without_notifier_does_nothing():
    ctx = PluginContext(Settings.load(settings_path()), Translator("fr"))
    ctx.notify("rien")  # pas d'erreur


def test_real_thread_timer_fires():
    import threading
    done = threading.Event()
    service = TimerService(on_done=lambda t: done.set())
    service.start(0)
    assert done.wait(2)
    assert service.active() == []
