"""Recette de la V1 : chaque exemple du cahier des charges, tapé dans Willow entier.

Critère de fin de la V1 : toutes les commandes V1 marchent à l'écrit. Tous les
plugins sont branchés, avec de faux lanceurs : rien ne s'ouvre réellement.
"""

from datetime import datetime

import pytest

from tests.fakes import FakeSystem
from willow.core.dispatcher import Dispatcher
from willow.core.history import History
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.plugins import create_plugins
from willow.plugins.apps import AppsPlugin
from willow.plugins.base import PluginContext, ResponseKind
from willow.plugins.files import FilesPlugin
from willow.plugins.info import InfoPlugin
from willow.plugins.media import MediaPlugin
from willow.plugins.reminders import RemindersPlugin
from willow.plugins.system import SystemPlugin
from willow.services.app_index import AppEntry, AppIndex
from willow.services.file_search import FileHit, FileSearch
from willow.services.timers import TimerService

NOW = datetime(2026, 12, 15, 14, 30)
HOME = r"C:\Users\Test"
APPS = ["Spotify", "Word", "Discord", "Steam", "Calculatrice"]
FILES = [
    FileHit(HOME + r"\Documents\CV 2026.pdf"),
    FileHit(HOME + r"\Documents\Factures\Facture mars 2026.pdf"),
    FileHit(HOME + r"\Documents\Factures\Facture avril 2026.pdf"),
]


def fake_index(query):
    words = [w for group in query.groups for w in group]
    return [f for f in FILES if any(w in f.name.lower() for w in words)]


class World:
    """Willow complet, et tout ce qu'il aurait fait."""

    def __init__(self):
        self.done = []
        self.system = FakeSystem(volume=40, brightness=70)
        self.timers = []
        self.notes = []
        settings = Settings.load(settings_path())
        apps = AppsPlugin(
            index=AppIndex(builder=lambda: [AppEntry(n, f"id:{n}", "appsfolder") for n in APPS]),
            launcher=lambda e: self.done.append(("appli", e.name)),
        )
        files = FilesPlugin(search=FileSearch(index=fake_index),
                            opener=lambda p: self.done.append(("fichier", p.rsplit("\\", 1)[1])))
        info = InfoPlugin(now=lambda: NOW, timers=TimerService(
            scheduler=lambda s, cb: self.timers.append(s), clock=lambda: 0.0))
        reminders = RemindersPlugin(now=lambda: NOW, checker_interval=0)
        replace = {
            "apps": apps, "files": files, "info": info, "reminders": reminders,
            "system": SystemPlugin(backend=self.system),
            "media": MediaPlugin(backend=self.system),
        }
        plugins = [replace.get(p.id, p) for p in create_plugins()]
        for p in plugins:
            if p.id == "web":
                p._open_url = lambda url: self.done.append(("site", url))
        ctx = PluginContext(settings, Translator("fr"), notifier=self.notes.append,
                            history=History(settings))
        self.dispatcher = Dispatcher(plugins, ctx)
        for p in plugins:
            if p.id in ("info", "reminders"):
                p.start(ctx)
        self.reminders = reminders

    def say(self, text):
        return self.dispatcher.handle(text)


@pytest.fixture
def world():
    return World()


# --- Applis, sites, fichiers --------------------------------------------------------


@pytest.mark.parametrize(
    "command, action",
    [
        ("ouvre Spotify", ("appli", "Spotify")),  # appli installée : avant le site
        ("lance Word", ("appli", "Word")),
        ("open Spotify", ("appli", "Spotify")),
        ("launch Word", ("appli", "Word")),
        ("ouvre YouTube", ("site", "https://www.youtube.com")),
        ("open YouTube", ("site", "https://www.youtube.com")),
        ("trouve mon CV", ("fichier", "CV 2026.pdf")),
        ("find my resume", ("fichier", "CV 2026.pdf")),
        ("ouvre la facture de mars", ("fichier", "Facture mars 2026.pdf")),
    ],
)
def test_open_things(world, command, action):
    response = world.say(command)
    assert response.kind is ResponseKind.SILENT, response.text  # succès : silencieux
    assert world.done == [action]


@pytest.mark.parametrize("command", ["cherche recette crêpes", "search crepe recipe"])
def test_web_search(world, command):
    assert world.say(command).kind is ResponseKind.SILENT
    kind, url = world.done[0]
    assert kind == "site" and "google" in url and "cr" in url


def test_app_suggestion(world):
    response = world.say("ouvre spoti")
    assert response.kind is ResponseKind.CONFIRM and "Spotify" in response.text
    world.say("oui")
    assert world.done == [("appli", "Spotify")]


def test_several_files_listed(world):
    response = world.say("trouve mes factures")
    assert response.kind is ResponseKind.CHOICES and len(response.choices) == 2


# --- Contrôle du PC et musique ----------------------------------------------------------


@pytest.mark.parametrize(
    "command, call",
    [
        ("monte le son", ("set_volume", 50)),
        ("volume up", ("set_volume", 50)),
        ("luminosité à 50", ("set_brightness", 50)),
        ("pause", ("press_media_key", "play_pause")),
        ("suivant", ("press_media_key", "next")),
        ("précédent", ("press_media_key", "previous")),
        ("next", ("press_media_key", "next")),
        ("previous", ("press_media_key", "previous")),
    ],
)
def test_pc_and_music(world, command, call):
    assert world.say(command).kind is ResponseKind.SILENT
    assert world.system.calls == [call]


@pytest.mark.parametrize(
    "command, call",
    [
        ("verrouille", "lock_workstation"),
        ("lock", "lock_workstation"),
        ("éteins l'ordinateur", "shutdown_computer"),
        ("shut down the computer", "shutdown_computer"),
    ],
)
def test_power_actions_ask_first(world, command, call):
    assert world.say(command).kind is ResponseKind.CONFIRM
    assert world.system.calls == []  # rien tant que ce n'est pas confirmé
    world.say("non")
    assert world.system.calls == []
    world.say(command)
    world.say("oui")
    assert world.system.calls == [(call,)]


def test_cancel_with_laisse_tomber(world):
    world.say("éteins l'ordinateur")
    assert world.say("laisse tomber").kind is ResponseKind.SILENT
    assert world.say("oui").kind is ResponseKind.ANSWER  # plus rien à confirmer
    assert world.system.calls == []


# --- Infos rapides ---------------------------------------------------------------------


def test_quick_infos(world):
    assert world.say("quelle heure est-il").text == "Il est 14 heures 30."
    assert world.say("what time is it").text == "Il est 14 heures 30."  # réponse dans la langue réglée
    assert world.say("minuteur 10 minutes").kind is ResponseKind.SILENT
    assert world.timers == [600]
    assert world.say("set a timer").kind is ResponseKind.ANSWER  # demande la durée
    response = world.say("rappelle-moi d'appeler Léa à 18h")
    assert response.text == "Rappel noté : « appeler Léa », aujourd'hui à 18 h 00."
    assert [r.task for r in world.reminders.store.pending()] == ["appeler Léa"]


# --- Willow lui-même ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "command, app_command",
    [("Willow, pause", "pause"), ("Willow, éteins-toi", "quit"), ("shut down", "quit")],
)
def test_willow_commands(world, command, app_command):
    response = world.say(command)
    assert response.kind is ResponseKind.SILENT and response.app_command == app_command


@pytest.mark.parametrize("command", ["qu'est-ce que tu sais faire ?", "what can you do?"])
def test_help_lists_every_plugin(world, command):
    text = world.say(command).text
    for words in ("Spotify", "YouTube", "volume", "pause", "heure", "rappel", "CV"):
        assert words.lower() in text.lower(), words


def test_never_mind(world):
    assert world.say("never mind").kind is ResponseKind.SILENT


def test_unknown_command_always_answers(world):
    response = world.say("zorglub bidule truc")
    assert response.kind in (ResponseKind.ERROR, ResponseKind.CONFIRM)
    assert response.text
