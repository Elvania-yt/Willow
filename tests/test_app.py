"""Tests d'intégration : l'application entière, sans boucle exec() ni écran."""

import uuid

import pytest

from tests.conftest import process_events_until
from willow.app import WillowApp
from willow.core.paths import settings_path
from willow.core.settings import Settings


@pytest.fixture
def app(qapp):
    settings = Settings.load(settings_path())
    # Raccourci que personne ne peut presser : le test ne gêne pas l'utilisateur.
    settings.set("general.hotkey", "ctrl+alt+shift+f21")
    settings.set("general.language", "fr")
    willow = WillowApp([])
    willow.qt_app = qapp
    willow.settings = settings
    willow.setup(f"WillowTest-{uuid.uuid4().hex[:8]}")
    yield willow
    willow.shutdown()


def test_setup_registers_hotkey(app):
    assert app.hotkey.current.to_string() == "ctrl+alt+shift+f21"


def test_language_change_rebuilds_panel_in_english(app, qapp):
    app.open_settings("personality")
    old_panel = app.panel
    old_panel.language_card.combo.setCurrentIndex(2)  # English
    assert process_events_until(qapp, lambda: app.panel is not old_panel)
    assert app.panel.windowTitle() == "Willow settings"
    assert app.panel.current_page_name() == "personality"
    assert app.tray.quit_action.text() == "Quit Willow"
    assert app.bar.edit.placeholderText() == "What can I do?"


def test_tone_change_updates_bar(app, qapp):
    app.open_settings()
    old_panel = app.panel
    old_panel.tone_card.combo.setCurrentIndex(1)  # majordome
    assert process_events_until(qapp, lambda: app.panel is not old_panel)
    assert app.bar.edit.placeholderText() == "Que puis-je faire pour vous ?"


def test_hotkey_setting_change_is_applied(app):
    app.settings.set("general.hotkey", "ctrl+alt+shift+f20")
    assert app.hotkey.current.to_string() == "ctrl+alt+shift+f20"


def test_hotkey_resumes_when_paused(app):
    app.state.pause()
    app._on_hotkey()
    assert not app.state.is_paused
    assert app.bar.isVisible()
    app._on_hotkey()
    assert not app.bar.isVisible()


def test_panel_and_tray_quit_buttons_quit(app, monkeypatch):
    calls = []
    monkeypatch.setattr(app, "quit", lambda: calls.append(True))
    app.open_settings()
    app.panel.quit_card.button.click()
    app.tray.quit_action.trigger()
    assert calls == [True, True]
