"""Historique, apprentissage, dossiers interdits et sections du panneau."""

import logging
import sqlite3

import pytest

from tests.test_apps import fake_entries
from willow.core import forbidden
from willow.core.dispatcher import Dispatcher
from willow.core.history import History
from willow.core.i18n import Translator
from willow.core.paths import database_path, settings_path
from willow.core.settings import Settings
from willow.plugins.apps import AppsPlugin
from willow.plugins.assistant import AssistantPlugin
from willow.plugins.base import PluginContext, ResponseKind
from willow.plugins.info import InfoPlugin
from willow.plugins.open import OpenPlugin
from willow.plugins.reminders import RemindersPlugin
from willow.services.app_index import AppIndex
from willow.ui.panel.window import SettingsWindow

PERSO = r"C:\Users\me\Perso"

# --- Dossiers interdits ----------------------------------------------------------


@pytest.mark.parametrize(
    "path, inside",
    [
        (PERSO, True),
        (r"c:\users\ME\perso\notes.txt", True),
        (r"C:/Users/me/Perso/sous/dossier/x.docx", True),
        (r"C:\Users\me\Perso\\", True),
        (r"C:\Users\me\Perso2\notes.txt", False),  # même début, autre dossier
        (r"C:\Users\me\Perso\..\Autre\x.txt", False),
        (r"C:\Users\me", False),  # le parent n'est pas interdit
        (r"D:\Users\me\Perso\x", False),
    ],
)
def test_is_forbidden(path, inside):
    assert forbidden.is_forbidden(path, [PERSO]) is inside


def test_whole_drive_can_be_forbidden():
    assert forbidden.is_forbidden(r"D:\a\b.txt", ["D:\\"])
    assert not forbidden.is_forbidden(r"C:\a\b.txt", ["D:\\"])


def test_no_forbidden_folders():
    assert not forbidden.is_forbidden(PERSO, [])
    assert not forbidden.touches_forbidden(PERSO, [])
    assert forbidden.redact(PERSO, []) == PERSO


def test_plain_text_is_not_a_path():
    # « trouve mon cv » ne doit pas être lu comme un chemin relatif au dossier courant.
    assert not forbidden.touches_forbidden("trouve mon cv", [PERSO, "C:\\"])


def test_redact_hides_paths():
    text = rf"Erreur sur {PERSO}\Banque\relevé.pdf et C:/Users/me/Perso/x.txt"
    redacted = forbidden.redact(text, [PERSO])
    assert "Banque" not in redacted and "x.txt" not in redacted
    assert forbidden.MASK in redacted
    assert forbidden.redact(r"C:\Users\me\Perso2\ok.txt", [PERSO]) == r"C:\Users\me\Perso2\ok.txt"


def test_redacting_filter_on_messages_args_and_exceptions(tmp_path):
    folders = [PERSO]
    logger = logging.getLogger("willow.test_redact")
    stream_path = tmp_path / "log.txt"
    handler = logging.FileHandler(stream_path, encoding="utf-8")
    handler.addFilter(forbidden.RedactingFilter(lambda: folders))
    logger.addHandler(handler)
    try:
        logger.warning("Ouverture de %s", rf"{PERSO}\secret.txt")
        missing = PERSO + "\\introuvable\\secret2.txt"
        try:
            open(missing)
        except OSError:
            logger.exception("Échec")
    finally:
        logger.removeHandler(handler)
        handler.close()
    content = stream_path.read_text(encoding="utf-8")
    assert "secret" not in content
    assert content.count(forbidden.MASK) >= 2


# --- Historique -------------------------------------------------------------------


@pytest.fixture
def settings():
    return Settings.load(settings_path())


@pytest.fixture
def history(settings):
    return History(settings)


def test_record_command_and_disable(history, settings):
    history.record_command("ouvre Spotify", "open.any")
    settings.set("privacy.history_enabled", False)
    history.record_command("ouvre Discord", "open.any")
    assert history.commands() == [("ouvre Spotify", "open.any")]


def test_forbidden_paths_never_recorded(history, settings):
    settings.set(forbidden.SETTING, [PERSO])
    history.record_command(rf"ouvre {PERSO}\journal.txt", "files.open")
    history.record_use("file", rf"{PERSO}\journal.txt")
    history.learn("choice", "journal", rf"{PERSO}\journal.txt")
    assert history.commands() == []
    assert history.usage_boost("file", rf"{PERSO}\journal.txt") == 0
    assert history.learned("choice", "journal") is None


def test_usage_boost_grows_and_is_capped(history):
    assert history.usage_boost("app", "spotify") == 0
    history.record_use("app", "spotify")
    assert history.usage_boost("app", "spotify") == 1
    for _ in range(2):
        history.record_use("app", "spotify")
    assert history.usage_boost("app", "spotify") == 2
    for _ in range(20):
        history.record_use("app", "spotify")
    assert history.usage_boost("app", "spotify") == 3


def test_disabled_history_uses_nothing(history, settings):
    history.record_use("app", "spotify")
    history.learn("alias", "spoti", "ouvre spotify")
    settings.set("privacy.history_enabled", False)
    assert history.usage_boost("app", "spotify") == 0
    assert history.learned("alias", "spoti") is None


def test_learned_phrase_is_normalized(history):
    history.learn("alias", "Ouvre  SPOTI !", "ouvre spotify")
    assert history.learned("alias", "ouvre spoti") == "ouvre spotify"


def test_clear_erases_everything_but_reminders(history):
    from datetime import datetime

    from willow.services.reminders import ReminderStore

    ReminderStore().add("garder", datetime(2030, 1, 1), datetime(2026, 1, 1))
    history.record_command("ouvre Spotify", "open.any")
    history.record_use("app", "spotify")
    history.learn("alias", "spoti", "ouvre spotify")
    history.clear()
    assert history.commands() == []
    assert history.usage_boost("app", "spotify") == 0
    assert history.learned("alias", "spoti") is None
    assert len(ReminderStore().pending()) == 1


def test_cleared_text_is_gone_from_the_file(history):
    history.record_command("ouvre le dossier ultrasecretxyz", "open.any")
    history.clear()
    with sqlite3.connect(database_path()) as conn:
        conn.execute("PRAGMA wal_checkpoint")
    assert b"ultrasecretxyz" not in database_path().read_bytes()


def test_purge_after_forbidding_a_folder(history, settings):
    history.record_use("file", rf"{PERSO}\journal.txt")
    history.record_use("file", r"C:\Users\me\Documents\cv.pdf")
    history.record_command(rf"ouvre {PERSO}\journal.txt", "files.open")
    settings.set(forbidden.SETTING, [PERSO])
    history.purge_forbidden()
    settings.set(forbidden.SETTING, [])  # pour pouvoir relire sans filtre
    assert history.usage_boost("file", rf"{PERSO}\journal.txt") == 0
    assert history.usage_boost("file", r"C:\Users\me\Documents\cv.pdf") == 1
    assert history.commands() == []


def test_forget_texts_of_older_versions(history):
    history.record_command("rappelle-moi d'appeler Léa ultrasecretxyz à 18h", "reminders.add")
    history.record_command("ouvre Spotify", "open.any")
    history.forget_texts(["reminders.add", "reminders.cancel"])
    assert history.commands() == [("", "reminders.add"), ("ouvre Spotify", "open.any")]
    with sqlite3.connect(database_path()) as conn:
        conn.execute("PRAGMA wal_checkpoint")
    assert b"ultrasecretxyz" not in database_path().read_bytes()


def test_history_limit(history, monkeypatch):
    monkeypatch.setattr("willow.core.history.MAX_HISTORY", 5)
    for i in range(12):
        history.record_command(f"commande {i}", "x")
    assert [t for t, _ in history.commands()] == [f"commande {i}" for i in range(7, 12)]


# --- Apprentissage dans les commandes ------------------------------------------------


@pytest.fixture
def env(settings, history):
    launched = []
    apps = AppsPlugin(index=AppIndex(builder=fake_entries),
                      launcher=lambda entry: launched.append(entry.name))
    ctx = PluginContext(settings, Translator("fr"), history=history)
    plugins = [AssistantPlugin(), OpenPlugin(), apps, InfoPlugin()]
    return Dispatcher(plugins, ctx), launched, history


def test_commands_are_recorded(env):
    dispatcher, launched, history = env
    dispatcher.handle("ouvre Spotify")
    assert history.commands() == [("ouvre Spotify", "open.any")]


def test_accepted_suggestion_becomes_alias(env):
    dispatcher, launched, history = env
    response = dispatcher.handle("kel heur")  # mal tapé : « quelle heure » ?
    assert response.kind is ResponseKind.CONFIRM
    dispatcher.handle("oui")
    assert history.learned("alias", "kel heur") == "quelle heure"
    # La fois suivante : compris directement, sans question.
    assert dispatcher.brain.parse("kel heur").intent is None
    assert dispatcher.handle("kel heur").text.startswith("Il est")


def test_reminder_text_is_never_in_the_history(settings, history):
    ctx = PluginContext(settings, Translator("fr"), history=history)
    dispatcher = Dispatcher([AssistantPlugin(), RemindersPlugin(checker_interval=0)], ctx)
    dispatcher.handle("rappelle-moi d'appeler Léa à 18h")
    dispatcher.handle("annule le rappel appeler Léa")
    assert history.commands() == [("", "reminders.add"), ("", "reminders.cancel")]


def test_accepted_reminder_suggestion_is_not_learned(settings, history):
    ctx = PluginContext(settings, Translator("fr"), history=history)
    dispatcher = Dispatcher([AssistantPlugin(), RemindersPlugin(checker_interval=0)], ctx)
    dispatcher._accept_suggestion("rapel Léa à 18h", "rappel Léa à 18h")
    assert history.learned("alias", "rapel Léa à 18h") is None


def test_alias_ignored_when_history_disabled(env, settings):
    dispatcher, launched, history = env
    dispatcher.handle("kel heur")
    dispatcher.handle("oui")
    settings.set("privacy.history_enabled", False)
    assert dispatcher.handle("kel heur").kind is ResponseKind.CONFIRM


def test_choice_in_list_is_remembered(env):
    dispatcher, launched, history = env
    response = dispatcher.handle("ouvre visual studio")
    assert response.kind is ResponseKind.CHOICES
    labels = [c.label for c in response.choices]
    dispatcher.handle("le 2")
    assert launched == [labels[1]]
    response = dispatcher.handle("ouvre visual studio")
    assert response.kind is ResponseKind.SILENT
    assert launched == [labels[1], labels[1]]


def test_accepted_did_you_mean_is_remembered(env):
    dispatcher, launched, history = env
    assert dispatcher.handle("ouvre spoti").kind is ResponseKind.CONFIRM
    dispatcher.handle("oui")
    assert dispatcher.handle("ouvre spoti").kind is ResponseKind.SILENT
    assert launched == ["Spotify", "Spotify"]


def test_frequent_app_wins_a_tie(env):
    dispatcher, launched, history = env
    key = next(e.key for e in fake_entries() if e.name == "Visual Studio 2022")
    history.record_use("app", key)  # bonus 1 : pas assez pour trancher
    assert dispatcher.handle("ouvre visual studio").kind is ResponseKind.CHOICES
    dispatcher.clear_pending()
    for _ in range(6):  # bonus 3 : l'appli habituelle passe devant
        history.record_use("app", key)
    assert dispatcher.handle("ouvre visual studio").kind is ResponseKind.SILENT
    assert launched == ["Visual Studio 2022"]


def test_usage_boost_never_promotes_a_bad_match(env):
    dispatcher, launched, history = env
    for _ in range(50):
        history.record_use("app", next(e.key for e in fake_entries() if e.name == "Steam"))
    dispatcher.handle("ouvre spotify")
    assert launched == ["Spotify"]


def test_broken_database_never_breaks_a_command(env, monkeypatch):
    dispatcher, launched, history = env

    def broken(*a, **k):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(history.db, "connect", broken)
    assert dispatcher.handle("ouvre Spotify").kind is ResponseKind.SILENT
    assert launched == ["Spotify"]


# --- Panneau ------------------------------------------------------------------------


@pytest.fixture
def panel_factory(qapp, settings):
    windows = []

    def make(**kwargs):
        window = SettingsWindow(settings, Translator("fr"), lambda: None, **kwargs)
        windows.append(window)
        return window

    yield make
    for window in windows:
        window.close()
        window.deleteLater()


def _folder_titles(window):
    from willow.ui.panel.cards import ButtonCard

    return [card.titleLabel.text() for card in window.folders_group.findChildren(ButtonCard)]


def test_panel_has_files_and_privacy_pages(panel_factory):
    window = panel_factory()
    for name in ("files", "privacy"):
        window.show_page(name)
        assert window.current_page_name() == name


def test_add_and_remove_forbidden_folder(panel_factory, settings, qapp):
    chosen = [r"C:\Users\me\Perso"]
    window = panel_factory(pick_folder=lambda: chosen[0])
    assert _folder_titles(window) == ["Aucun dossier interdit pour l'instant."]
    window.add_forbidden_folder()
    assert settings.get(forbidden.SETTING) == [PERSO]
    qapp.processEvents()
    assert _folder_titles(window) == [PERSO]
    window.add_forbidden_folder()  # déjà présent : pas de doublon
    chosen[0] = rf"{PERSO}\Banque"
    window.add_forbidden_folder()  # sous-dossier d'un dossier déjà interdit
    assert settings.get(forbidden.SETTING) == [PERSO]
    window.remove_forbidden_folder(PERSO)
    assert settings.get(forbidden.SETTING) == []


def test_parent_folder_replaces_its_subfolders(panel_factory, settings):
    chosen = [rf"{PERSO}\Banque"]
    window = panel_factory(pick_folder=lambda: chosen[0])
    window.add_forbidden_folder()
    chosen[0] = PERSO
    window.add_forbidden_folder()
    assert settings.get(forbidden.SETTING) == [PERSO]


def test_cancelled_folder_dialog_changes_nothing(panel_factory, settings):
    window = panel_factory(pick_folder=lambda: None)
    window.add_forbidden_folder()
    assert settings.get(forbidden.SETTING) == []


def test_history_switch(panel_factory, settings):
    window = panel_factory()
    assert window.history_card.switch.isChecked()
    window.history_card.switch.setChecked(False)
    assert settings.get("privacy.history_enabled") is False


def test_clear_history_asks_first(panel_factory):
    cleared = []
    answers = [False]
    window = panel_factory(clear_history=lambda: cleared.append(1),
                           ask_yes_no=lambda title, text: answers[0])
    window.clear_history()
    assert cleared == []
    answers[0] = True
    window.clear_history()
    assert cleared == [1]
