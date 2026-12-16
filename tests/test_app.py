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


def _submit(app, qapp, text):
    """Tape une commande dans la barre et attend la réponse."""
    responses = []
    app.runner.finished.connect(responses.append)
    app.bar.open()
    app.bar.edit.setText(text)
    app.bar._submit()
    assert process_events_until(qapp, lambda: responses, timeout_ms=5000)
    app.runner.finished.disconnect(responses.append)
    qapp.processEvents()
    return responses[0]


def test_typed_command_pauses_willow_and_closes_bar(app, qapp):
    _submit(app, qapp, "Willow, pause")
    assert app.state.is_paused
    assert not app.bar.isVisible()  # succès : rien n'est affiché
    assert not app.bar.edit.isReadOnly()


def test_question_gets_an_answer_in_the_bar(app, qapp):
    _submit(app, qapp, "qu'est-ce que tu sais faire ?")
    assert app.bar.isVisible()
    assert app.bar.response.isVisible()
    assert "•" in app.bar.response.text()


def test_unknown_command_shows_error(app, qapp):
    _submit(app, qapp, "zorglub bidule")
    assert "zorglub bidule" in app.bar.response.text()
    assert not app.bar.edit.isReadOnly()  # on peut retaper tout de suite


def test_typed_settings_command_opens_panel(app, qapp):
    _submit(app, qapp, "ouvre les réglages")
    assert app.panel is not None and app.panel.isVisible()


def test_typed_quit_command_quits(app, qapp, monkeypatch):
    calls = []
    monkeypatch.setattr(app, "quit", lambda: calls.append(True))
    _submit(app, qapp, "éteins-toi")
    assert calls == [True]


def test_closing_bar_drops_pending_question(app, qapp):
    response = _submit(app, qapp, "c'est bon")  # pas compris : « tu voulais dire… ? »
    assert response.on_yes is not None
    assert app.dispatcher.has_pending
    assert app.bar.buttons.isVisible()
    app.bar.hide()
    app.runner.wait(2000)
    assert not app.dispatcher.has_pending


def test_panel_and_tray_quit_buttons_quit(app, monkeypatch):
    calls = []
    monkeypatch.setattr(app, "quit", lambda: calls.append(True))
    app.open_settings()
    app.panel.quit_card.button.click()
    app.tray.quit_action.trigger()
    assert calls == [True, True]


def test_timer_notification_reaches_tray_from_worker_thread(app, qapp, monkeypatch):
    shown = []
    monkeypatch.setattr(app.tray, "show_message", shown.append)
    _submit(app, qapp, "minuteur 1 seconde")
    assert not app.bar.isVisible()  # minuteur lancé : silencieux
    assert process_events_until(qapp, lambda: shown, timeout_ms=5000)
    assert shown == ["Minuteur de 1 seconde terminé."]


def test_clear_history_from_app(app, qapp):
    _submit(app, qapp, "Willow, pause")
    assert app.history.commands()
    app.clear_history()
    assert app.history.commands() == []
    assert app.bar._history == []


def test_forbidden_paths_redacted_in_log_and_purged(app, tmp_path):
    import logging

    from willow.core import forbidden

    secret = r"C:\Users\me\Perso"
    app.history.record_use("file", secret + r"\journal.txt")
    log_file = tmp_path / "redact.log"
    handler = logging.FileHandler(log_file, encoding="utf-8")
    root = logging.getLogger()
    root.addHandler(handler)
    handler.addFilter(app.log_filter)
    try:
        app.settings.set(forbidden.SETTING, [secret])
        logging.getLogger("willow.test").warning("Fichier %s", secret + r"\journal.txt")
    finally:
        root.removeHandler(handler)
        handler.close()
    assert "journal" not in log_file.read_text(encoding="utf-8")
    app.settings.set(forbidden.SETTING, [])
    assert app.history.usage_boost("file", secret + r"\journal.txt") == 0  # oublié
