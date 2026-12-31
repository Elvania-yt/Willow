"""Rappels : lecture du moment, base SQLite, rappels manqués, commandes."""

import threading
from datetime import datetime, timedelta

import pytest

from willow.core.database import Database
from willow.core.dates import format_when
from willow.core.dispatcher import Dispatcher
from willow.core.i18n import Translator
from willow.core.paths import database_path, settings_path
from willow.core.settings import Settings
from willow.core.when import parse_when
from willow.plugins import create_plugins
from willow.plugins.base import PluginContext, ResponseKind
from willow.plugins.reminders import RemindersPlugin
from willow.services.reminders import ReminderChecker, ReminderStore

NOW = datetime(2026, 12, 15, 14, 30)  # un mardi


@pytest.mark.parametrize(
    "text, due, task",
    [
        ("d'appeler Léa à 18h", "2026-12-15 18:00", "appeler Léa"),
        ("appeler Léa à 18 h 30", "2026-12-15 18:30", "appeler Léa"),
        ("à 18h30 d'appeler Léa", "2026-12-15 18:30", "appeler Léa"),
        ("appeler Léa à 18 heures 30", "2026-12-15 18:30", "appeler Léa"),
        ("faire la vaisselle à 18:30 stp", "2026-12-15 18:30", "faire la vaisselle"),
        ("appeler maman à 9h", "2026-12-16 09:00", "appeler maman"),  # passé : demain
        ("appeler maman à midi", "2026-12-16 12:00", "appeler maman"),
        ("à minuit de dormir", "2026-12-16 00:00", "dormir"),
        ("appeler Léa demain", "2026-12-16 09:00", "appeler Léa"),
        ("appeler Léa demain à 8h", "2026-12-16 08:00", "appeler Léa"),
        ("appeler Léa après-demain", "2026-12-17 09:00", "appeler Léa"),
        ("sortir le chien ce soir", "2026-12-15 20:00", "sortir le chien"),
        ("sortir le chien à 8h ce soir", "2026-12-15 20:00", "sortir le chien"),
        ("sortir le chien à 8 heures du soir", "2026-12-15 20:00", "sortir le chien"),
        ("demain après-midi", "2026-12-16 14:00", ""),
        ("cet après-midi à 16h", "2026-12-15 16:00", ""),
        ("dans 10 minutes de sortir le gâteau", "2026-12-15 14:40", "sortir le gâteau"),
        ("sortir le gâteau dans 10 minutes", "2026-12-15 14:40", "sortir le gâteau"),
        ("dans une heure et demie", "2026-12-15 16:00", ""),
        ("dans 2 jours d'arroser les plantes", "2026-12-17 14:30", "arroser les plantes"),
        ("payer le loyer lundi", "2026-12-21 09:00", "payer le loyer"),
        ("payer le loyer mardi à 10h", "2026-12-22 10:00", "payer le loyer"),  # mardi passé
        ("payer le loyer mardi à 16h", "2026-12-15 16:00", "payer le loyer"),
        ("payer le loyer mardi prochain", "2026-12-22 09:00", "payer le loyer"),
        ("le 25 décembre d'appeler papi", "2026-12-25 09:00", "appeler papi"),
        ("le 1er janvier de souhaiter la bonne année", "2027-01-01 09:00",
         "souhaiter la bonne année"),
        ("envoyer le mail à Paul à 17h", "2026-12-15 17:00", "envoyer le mail à Paul"),
        ("acheter 2 pains à 18h", "2026-12-15 18:00", "acheter 2 pains"),
        ("to call mom at 6pm", "2026-12-15 18:00", "call mom"),
        ("to call mom at 6", "2026-12-15 18:00", "call mom"),  # 6 h passé : 18 h
        ("to call mom at 6:30", "2026-12-15 18:30", "call mom"),
        ("to call mom tomorrow at 9am", "2026-12-16 09:00", "call mom"),
        ("to call mom in 20 minutes", "2026-12-15 14:50", "call mom"),
        ("in an hour", "2026-12-15 15:30", ""),
        ("to call mom next monday", "2026-12-21 09:00", "call mom"),
        ("on friday to call mom", "2026-12-18 09:00", "call mom"),
        ("to call mom on December 25", "2026-12-25 09:00", "call mom"),
        ("to buy bread tonight", "2026-12-15 20:00", "buy bread"),
        ("to buy bread this afternoon", "2026-12-15 15:30", "buy bread"),  # déjà commencé
        ("at 12am", "2026-12-16 00:00", ""),
        ("for 5pm", "2026-12-15 17:00", ""),
        # Un mot qui commence par « de », « of », « to »… n'est pas coupé.
        ("de demander l'heure à Paul à 18h", "2026-12-15 18:00", "demander l'heure à Paul"),
        ("des croissants à 18h", "2026-12-15 18:00", "des croissants"),
        ("d'offrir des fleurs à 18h", "2026-12-15 18:00", "offrir des fleurs"),
        ("total the bill at 6pm", "2026-12-15 18:00", "total the bill"),
    ],
)
def test_parse_when(text, due, task):
    when = parse_when(text, NOW)
    assert when is not None
    assert when.due == datetime.fromisoformat(due)
    assert when.task == task
    assert not when.past


@pytest.mark.parametrize("text", ["aujourd'hui à 9h d'appeler maman", "ce matin d'appeler"])
def test_explicit_today_in_the_past(text):
    assert parse_when(text, NOW).past


@pytest.mark.parametrize(
    "text", ["d'appeler Léa", "appeler la banque", "appeler Léa à 25h", "le 30 février", ""]
)
def test_no_time_found(text):
    assert parse_when(text, NOW) is None


def test_format_when():
    assert format_when(datetime(2026, 12, 15, 18, 0), NOW, "fr") == "aujourd'hui à 18 h 00"
    assert format_when(datetime(2026, 12, 16, 9, 0), NOW, "fr") == "demain à 9 h 00"
    assert format_when(datetime(2026, 12, 14, 9, 0), NOW, "fr") == "hier à 9 h 00"
    assert format_when(datetime(2026, 12, 25, 9, 0), NOW, "fr") == "vendredi 25 décembre à 9 h 00"
    assert format_when(datetime(2027, 1, 1, 9, 0), NOW, "fr") == "vendredi 1er janvier 2027 à 9 h 00"
    assert format_when(datetime(2026, 12, 15, 18, 0), NOW, "en") == "today at 6:00 PM"
    assert format_when(datetime(2026, 12, 25, 9, 0), NOW, "en") == "Friday, December 25 at 9:00 AM"


# --- Base ---------------------------------------------------------------------


def test_store_roundtrip_and_take_due():
    store = ReminderStore()
    a = store.add("A", NOW + timedelta(hours=1), NOW)
    b = store.add("B", NOW - timedelta(hours=1), NOW)
    assert [r.task for r in store.pending()] == ["B", "A"]
    assert [r.id for r in store.take_due(NOW)] == [b.id]
    assert store.take_due(NOW) == []  # déjà fait
    assert [r.id for r in store.pending()] == [a.id]
    assert store.cancel(a.id)
    assert not store.cancel(a.id)
    assert store.pending() == []


def test_database_is_in_data_dir_and_survives_reopen():
    ReminderStore().add("Persistant", NOW + timedelta(days=1), NOW)
    assert database_path().exists()
    assert [r.task for r in ReminderStore(Database()).pending()] == ["Persistant"]


def test_database_recreated_if_deleted():
    store = ReminderStore()
    store.add("x", NOW, NOW)
    database_path().unlink()
    assert store.pending() == []


# --- Plugin -------------------------------------------------------------------


@pytest.fixture
def env():
    clock = [NOW]
    reminders = RemindersPlugin(now=lambda: clock[0], checker_interval=0)
    plugins = [reminders if p.id == "reminders" else p for p in create_plugins()]
    for p in plugins:  # pas d'index d'applis réel ni de navigateur
        if p.id == "apps":
            p.index._builder = lambda: []
            p._launch = lambda e: None
        if p.id == "web":
            p._open_url = lambda url: None
    notes = []
    ctx = PluginContext(Settings.load(settings_path()), Translator("fr"), notifier=notes.append)
    dispatcher = Dispatcher(plugins, ctx)
    reminders.start(ctx)
    return dispatcher, reminders, clock, notes


def test_add_answers_with_parsed_time_then_notifies(env):
    dispatcher, plugin, clock, notes = env
    response = dispatcher.handle("rappelle-moi d'appeler Léa à 18h")
    assert response.kind == ResponseKind.ANSWER
    assert response.text == "Rappel noté : « appeler Léa », aujourd'hui à 18 h 00."
    plugin.check_due()
    assert notes == []
    clock[0] = datetime(2026, 12, 15, 18, 0, 10)
    plugin.check_due()
    assert notes == ["Rappel : appeler Léa"]
    plugin.check_due()
    assert notes == ["Rappel : appeler Léa"]  # une seule fois


@pytest.mark.parametrize("command, task", [
    ("rappelle-moi le garage demain à 9h", "le garage"),
    ("rappelle-moi de la réunion demain à 9h", "la réunion"),
    ("fais-moi penser à la réunion demain à 9h", "la réunion"),
    ("rappelle-moi demain à 9h d'appeler le garage", "appeler le garage"),
    ("remind me about the garage tomorrow at 9am", "the garage"),
    ("rappelle-moi de demander un devis demain à 9h stp", "demander un devis"),
    ("mets une alarme à 7h", "C'est l'heure !"),
])
def test_task_is_kept_as_said(env, command, task):
    dispatcher, plugin, *_ = env
    dispatcher.handle(command)
    assert [r.task for r in plugin.store.pending()] == [task]


def test_long_task_is_never_cut(env):
    dispatcher, plugin, *_ = env
    task = "acheter " + " ".join(f"article{i}" for i in range(40))
    response = dispatcher.handle(f"rappelle-moi d'{task} à 18h")
    assert [r.task for r in plugin.store.pending()] == [task]
    assert plugin.store.pending()[0].due.hour == 18  # l'heure, en fin de phrase, est lue
    assert task in response.text


def test_add_without_time_asks_when(env):
    dispatcher, plugin, *_ = env
    response = dispatcher.handle("rappelle-moi d'appeler la banque")
    assert response.kind == ResponseKind.ERROR and "Pour quand" in response.text
    assert plugin.store.pending() == []
    assert "Pour quand" in dispatcher.handle("rappelle-moi").text


def test_add_in_the_past_is_refused(env):
    dispatcher, plugin, *_ = env
    response = dispatcher.handle("rappelle-moi aujourd'hui à 9h d'appeler maman")
    assert response.kind == ResponseKind.ERROR
    assert plugin.store.pending() == []


def test_add_without_task_uses_default_text(env):
    dispatcher, plugin, clock, notes = env
    dispatcher.handle("rappelle-moi dans 10 minutes")
    clock[0] += timedelta(minutes=10)
    plugin.check_due()
    assert notes == ["Rappel : C'est l'heure !"]


def test_missed_reminders_shown_at_startup(env):
    dispatcher, plugin, clock, notes = env
    dispatcher.handle("rappelle-moi d'appeler Léa à 18h")
    dispatcher.handle("rappelle-moi de sortir le chien demain")
    # Willow fermé, PC éteint… redémarrage le surlendemain.
    later = RemindersPlugin(now=lambda: datetime(2026, 12, 17, 10, 0), checker_interval=0)
    later.start(dispatcher.ctx)
    assert notes == [
        "Rappel manqué (mardi 15 décembre à 18 h 00) : appeler Léa\n"
        "Rappel manqué (hier à 9 h 00) : sortir le chien"
    ]
    assert later.store.pending() == []


def test_reminder_due_right_at_startup_is_not_missed(env):
    dispatcher, plugin, clock, notes = env
    dispatcher.handle("rappelle-moi dans 10 minutes de sortir le gâteau")
    fresh = RemindersPlugin(now=lambda: NOW + timedelta(minutes=10, seconds=20),
                            checker_interval=0)
    fresh.start(dispatcher.ctx)
    assert notes == ["Rappel : sortir le gâteau"]


def test_list_reminders(env):
    dispatcher, *_ = env
    assert dispatcher.handle("mes rappels").text == "Aucun rappel en attente."
    dispatcher.handle("rappelle-moi de payer le loyer lundi")
    dispatcher.handle("rappelle-moi d'appeler Léa à 18h")
    assert dispatcher.handle("quels sont mes rappels ?").text == (
        "Tes rappels :\n• appeler Léa — aujourd'hui à 18 h 00\n"
        "• payer le loyer — lundi 21 décembre à 9 h 00"
    )


def test_cancel_single_reminder_is_silent(env):
    dispatcher, plugin, *_ = env
    dispatcher.handle("rappelle-moi d'appeler Léa à 18h")
    assert dispatcher.handle("annule le rappel").kind == ResponseKind.SILENT
    assert plugin.store.pending() == []
    assert dispatcher.handle("annule le rappel").text == "Aucun rappel en attente."


def test_cancel_by_name(env):
    dispatcher, plugin, *_ = env
    dispatcher.handle("rappelle-moi d'appeler Léa à 18h")
    dispatcher.handle("rappelle-moi de payer le loyer lundi")
    assert dispatcher.handle("annule le rappel loyer").kind == ResponseKind.SILENT
    assert [r.task for r in plugin.store.pending()] == ["appeler Léa"]
    assert dispatcher.handle("annule le rappel dentiste").kind == ResponseKind.ERROR


def test_cancel_with_several_offers_choices(env):
    dispatcher, plugin, *_ = env
    dispatcher.handle("rappelle-moi d'appeler Léa à 18h")
    dispatcher.handle("rappelle-moi de payer le loyer lundi")
    response = dispatcher.handle("annule un rappel")
    assert response.kind == ResponseKind.CHOICES and len(response.choices) == 2
    assert dispatcher.handle("le deuxième").kind == ResponseKind.SILENT
    assert [r.task for r in plugin.store.pending()] == ["appeler Léa"]


def test_cancel_all_asks_confirmation(env):
    dispatcher, plugin, *_ = env
    dispatcher.handle("rappelle-moi d'appeler Léa à 18h")
    dispatcher.handle("rappelle-moi de payer le loyer lundi")
    assert dispatcher.handle("annule tous mes rappels").kind == ResponseKind.CONFIRM
    assert dispatcher.handle("non").kind != ResponseKind.CONFIRM
    assert len(plugin.store.pending()) == 2
    dispatcher.handle("annule tous mes rappels")
    dispatcher.handle("oui")
    assert plugin.store.pending() == []


def test_english_reminder(env):
    dispatcher, plugin, *_ = env
    dispatcher.ctx.translator = Translator("en")
    response = dispatcher.handle("remind me to call mom at 6pm")
    assert response.text == "Reminder set: “call mom”, today at 6:00 PM."


def test_task_text_never_logged(env, caplog):
    dispatcher, *_ = env
    with caplog.at_level("DEBUG"):
        dispatcher.handle("rappelle-moi d'appeler Léa à 18h")
    assert "Léa" not in caplog.text


def test_checker_thread_runs_and_stops():
    calls = threading.Event()
    checker = ReminderChecker(calls.set, interval=0.01)
    thread = threading.Thread(target=checker._run, daemon=True)
    thread.start()
    assert calls.wait(2)
    checker._stop.set()
    thread.join(2)
    assert not thread.is_alive()


def test_checker_survives_errors():
    count = []

    def boom():
        count.append(1)
        if len(count) >= 3:
            checker._stop.set()
        raise RuntimeError("base verrouillée")

    checker = ReminderChecker(boom, interval=0.01)
    checker._run()
    assert len(count) >= 3
