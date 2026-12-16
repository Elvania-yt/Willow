"""Assistant du premier lancement."""

import uuid

import pytest

from willow.app import WillowApp
from willow.core import forbidden
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.ui.first_run import FirstRunDialog


@pytest.fixture
def settings():
    return Settings.load(settings_path())


@pytest.fixture
def make(qapp, settings):
    dialogs = []

    def factory(**kwargs):
        dialog = FirstRunDialog(settings, Translator("fr"), **kwargs)
        dialogs.append(dialog)
        return dialog

    yield factory
    for dialog in dialogs:
        dialog.deleteLater()


def test_defaults_shown(make, settings):
    dialog = make()
    assert dialog.language.currentData() == "auto"
    assert dialog.autostart.currentData() == "delayed"
    assert dialog.hotkey_label.text() == "Ctrl+Alt+Espace"


def test_finish_saves_choices(make, settings):
    folders = iter([r"C:\Users\me\Perso", r"C:\Users\me\Perso\Banque", r"D:\Secret"])
    dialog = make(pick_folder=lambda: next(folders),
                  choose_hotkey=lambda: "ctrl+alt+shift+f20")
    dialog.language.setCurrentIndex(2)  # English
    dialog.autostart.setCurrentIndex(1)  # immédiat
    dialog.change_hotkey()
    for _ in range(3):
        dialog.add_folder()  # le sous-dossier de Perso est déjà couvert
    assert dialog.folders_label.text() == "C:\\Users\\me\\Perso\nD:\\Secret"
    dialog.finish()
    assert settings.get("general.language") == "en"
    assert settings.get("general.autostart") == "immediate"
    assert settings.get("general.hotkey") == "ctrl+alt+shift+f20"
    assert settings.get(forbidden.SETTING) == [r"C:\Users\me\Perso", r"D:\Secret"]
    assert settings.get("general.first_run_done") is True


def test_closing_keeps_defaults_and_never_asks_again(make, settings):
    dialog = make(pick_folder=lambda: r"C:\Users\me\Perso")
    dialog.add_folder()
    dialog.language.setCurrentIndex(2)
    dialog.reject()
    assert settings.get(forbidden.SETTING) == []
    assert settings.get("general.language") == "auto"
    assert settings.get("general.first_run_done") is True


def test_cancelled_hotkey_and_folder_change_nothing(make):
    dialog = make(pick_folder=lambda: None, choose_hotkey=lambda: None)
    dialog.change_hotkey()
    dialog.add_folder()
    assert dialog.hotkey_text == "ctrl+alt+space"
    assert dialog.folders == []


def test_app_shows_ready_message_after_wizard(qapp, settings, monkeypatch):
    settings.set("general.hotkey", "ctrl+alt+shift+f21")
    app = WillowApp([])
    app.qt_app = qapp
    app.settings = settings
    app.setup(f"WillowTest-{uuid.uuid4().hex[:8]}")
    shown = []
    monkeypatch.setattr(app.tray, "show_message", shown.append)
    try:
        app.show_first_run()
        app.first_run.finish()
        qapp.processEvents()
        assert shown and "Ctrl+Alt+Maj+F21" in shown[0]
        assert settings.get("general.first_run_done") is True
    finally:
        app.first_run.deleteLater()
        app.shutdown()
