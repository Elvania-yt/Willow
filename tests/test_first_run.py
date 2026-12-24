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


# --- Voix (V1.5) ---------------------------------------------------------------------

import threading  # noqa: E402

from tests.conftest import process_events_until  # noqa: E402
from willow.ui.voice_tools import ModelDownloader  # noqa: E402
from willow.voice import models  # noqa: E402
from willow.voice.audio import MicDevice  # noqa: E402


class WizardMic:
    def __init__(self, name, on_frame, fail=False):
        self.name, self.on_frame, self.fail = name, on_frame, fail
        self.started = self.stopped = False

    def start(self):
        if self.fail:
            raise OSError("refusé")
        self.started = True

    def stop(self):
        self.stopped = True


@pytest.fixture
def voice_wizard(make):
    def build(downloader=None, mic_fail=False):
        opened = []

        def factory(name, on_frame):
            mic = WizardMic(name, on_frame, mic_fail)
            opened.append(mic)
            return mic

        dialog = make(downloader=downloader,
                      microphones=lambda: [MicDevice(1, "Microphone (K66)", True),
                                           MicDevice(2, "Micro casque (HyperX)", False)],
                      mic_factory=factory)
        return dialog, opened

    return build


def test_voice_defaults(voice_wizard):
    dialog, _ = voice_wizard()
    assert dialog.voice_mode.currentData() == "hotkey"
    assert dialog.microphone.currentData() == ""
    assert [dialog.microphone.itemText(i) for i in range(dialog.microphone.count())] == [
        "Micro par défaut de Windows", "Microphone (K66)", "Micro casque (HyperX)"]
    assert "Hugging Face" in dialog.models_label.text()
    assert dialog.download_button.isVisibleTo(dialog)


def test_voice_choices_are_saved(voice_wizard, settings):
    dialog, _ = voice_wizard()
    dialog.microphone.setCurrentIndex(2)
    dialog.voice_mode.setCurrentIndex(2)
    dialog.finish()
    assert settings.get("voice.microphone") == "Micro casque (HyperX)"
    assert settings.get("voice.mode") == "text"


def test_always_listening_can_be_chosen(voice_wizard, settings):
    dialog, _ = voice_wizard()
    dialog.voice_mode.setCurrentIndex(1)
    dialog.finish()
    assert settings.get("voice.wake") is True and settings.get("voice.mode") == "hotkey"


def test_mic_test_in_wizard(voice_wizard, qapp):
    import numpy as np

    dialog, opened = voice_wizard()
    dialog.microphone.setCurrentIndex(2)
    dialog.toggle_mic_test()
    assert opened[0].name == "Micro casque (HyperX)" and opened[0].started
    opened[0].on_frame(np.full(512, 0.5, dtype=np.float32))
    assert process_events_until(qapp, lambda: dialog.mic_level.value() == 100)
    dialog.reject()  # fermer l'assistant ferme le micro
    assert opened[0].stopped


def test_mic_error_in_wizard(voice_wizard):
    dialog, _ = voice_wizard(mic_fail=True)
    dialog.toggle_mic_test()
    assert dialog.mic_error.isVisibleTo(dialog) and not dialog.mic_test.running


def test_download_continues_after_the_wizard(voice_wizard, qapp, monkeypatch):
    gate = threading.Event()

    def download(progress, cancelled):
        progress(10_000_000, 100_000_000)
        gate.wait(5)
        monkeypatch.setattr(models, "missing", lambda: [])

    downloader = ModelDownloader(download)
    dialog, _ = voice_wizard(downloader=downloader)
    dialog.toggle_download()
    assert process_events_until(qapp, lambda: dialog.models_bar.value() == 10)
    assert dialog.download_button.text() == "Annuler"
    dialog.finish()
    assert downloader.running  # l'assistant fermé, le téléchargement continue
    results = []
    downloader.finished.connect(results.append)
    gate.set()
    assert process_events_until(qapp, lambda: results) and results == [""]


def test_download_started_in_wizard_shows_in_panel(qapp, settings, monkeypatch):
    from willow.ui.panel.window import SettingsWindow

    gate = threading.Event()

    def download(progress, cancelled):
        progress(50_000_000, 100_000_000)
        gate.wait(5)

    downloader = ModelDownloader(download)
    downloader.start()
    assert process_events_until(qapp, lambda: downloader.last_progress)
    window = SettingsWindow(settings, Translator("fr"), lambda: None, downloader=downloader)
    try:
        page = window.voice_page
        assert page.models_bar.value() == 50
        assert page.models_card.button.text() == "Annuler"
    finally:
        gate.set()
        window.close()


def test_ready_message_mentions_voice_when_available(qapp, settings, monkeypatch):
    settings.set("general.hotkey", "ctrl+alt+shift+f21")
    app = WillowApp([])
    app.qt_app = qapp
    app.settings = settings
    app.setup(f"WillowTest-{uuid.uuid4().hex[:8]}")
    try:
        messages = []
        monkeypatch.setattr(app.tray, "show_message", messages.append)
        monkeypatch.setattr(app.voice, "available", lambda: True)
        app._first_run_done()
        assert "parle" in messages[-1]
        monkeypatch.setattr(app.voice, "available", lambda: False)
        app._first_run_done()
        assert "parle" not in messages[-1]
        # Modèles arrivés : préparation et message.
        warmed = []
        monkeypatch.setattr(app.voice, "available", lambda: True)
        monkeypatch.setattr(app.voice, "warm_up", lambda: warmed.append(1))
        app.downloader.finished.emit("")
        assert process_events_until(qapp, lambda: warmed)
        assert messages[-1].startswith("La voix est prête")
    finally:
        app.shutdown()
