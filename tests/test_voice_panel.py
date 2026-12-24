import threading

import pytest

from tests.conftest import process_events_until
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.ui.panel.window import SettingsWindow
from willow.voice import models
from willow.voice.audio import MicDevice


class FakeVoice:
    def __init__(self):
        self.said, self.cancels, self.warmups = [], 0, 0

    def speak(self, text):
        self.said.append(text)

    def cancel(self):
        self.cancels += 1

    def warm_up(self):
        self.warmups += 1


class PanelMic:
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
def make(qapp):
    windows = []

    def build(download=None, mics=("Microphone (K66)", "Micro casque (HyperX)"),
              mic_fail=False, settings=None):
        settings = settings or Settings.load(settings_path())
        opened = []

        def mic_factory(name, on_frame):
            mic = PanelMic(name, on_frame, mic_fail)
            opened.append(mic)
            return mic

        voice = FakeVoice()
        window = SettingsWindow(settings, Translator("fr"), lambda: None, voice=voice,
                                voice_page_options={
                                    "download": download or (lambda **kw: None),
                                    "microphones": lambda: [MicDevice(i, n, i == 0)
                                                            for i, n in enumerate(mics)],
                                    "mic_factory": mic_factory})
        windows.append(window)
        return window, window.voice_page, settings, voice, opened

    yield build
    for window in windows:
        window.close()


def test_voice_page_is_in_the_panel(make):
    window, page, *_ = make()
    window.show_page("voice")
    assert window.current_page_name() == "voice"


def test_missing_models_offer_a_download(make):
    _, page, *_ = make()
    assert "Hugging Face" in page.models_card.contentLabel.text()
    assert "442 Mo" in page.models_card.contentLabel.text()
    assert page.models_card.button.isVisibleTo(page.models_card)


def test_installed_models(make, monkeypatch):
    monkeypatch.setattr(models, "missing", lambda: [])
    _, page, *_ = make()
    assert page.models_card.contentLabel.text().startswith("Installés")
    assert not page.models_card.button.isVisibleTo(page.models_card)


def test_download_shows_progress_then_finishes(make, qapp, monkeypatch):
    gate = threading.Event()

    def download(progress, cancelled):
        progress(0, 100_000_000)
        progress(50_000_000, 100_000_000)
        gate.wait(5)
        monkeypatch.setattr(models, "missing", lambda: [])

    _, page, _, voice, _ = make(download=download)
    page.models_card.button.click()
    assert process_events_until(qapp, lambda: page.models_bar.value() == 50)
    assert page.models_card.contentLabel.text() == "Téléchargement : 50 / 100 Mo"
    assert page.models_card.button.text() == "Annuler"
    gate.set()
    assert process_events_until(qapp, lambda: not page.models_bar.isVisibleTo(page.models_card))
    assert page.models_card.contentLabel.text().startswith("Installés")
    assert voice.warmups == 1  # la voix se prépare aussitôt


def test_download_can_be_cancelled(make, qapp):
    started = threading.Event()

    def download(progress, cancelled):
        started.set()
        while not cancelled():
            pass
        raise models.DownloadCancelled

    _, page, *_ = make(download=download)
    page.toggle_download()
    assert started.wait(2)
    page.toggle_download()  # « Annuler »
    assert process_events_until(qapp, lambda: not page.models_bar.isVisibleTo(page.models_card))
    assert page.models_card.button.text() == "Télécharger"


def test_failed_download_says_so(make, qapp):
    def download(progress, cancelled):
        raise models.DownloadError("réseau")

    _, page, *_ = make(download=download)
    page.toggle_download()
    assert process_events_until(qapp, lambda: not page.models_bar.isVisibleTo(page.models_card))
    assert page.models_card.contentLabel.text().startswith("Téléchargement échoué")


def test_microphone_choice(make):
    _, page, settings, *_ = make()
    combo = page.mic_card.combo
    assert [combo.itemText(i) for i in range(combo.count())] == [
        "Micro par défaut de Windows", "Microphone (K66)", "Micro casque (HyperX)"]
    combo.setCurrentIndex(2)
    assert settings.get("voice.microphone") == "Micro casque (HyperX)"


def test_unplugged_microphone_stays_chosen(make):
    settings = Settings.load(settings_path())
    settings.set("voice.microphone", "Vieux micro USB")
    _, page, *_ = make(settings=settings)
    assert page.mic_card.combo.currentText() == "Vieux micro USB"


def test_mic_test_shows_level_and_stops(make, qapp):
    import numpy as np

    window, page, settings, voice, opened = make()
    settings.set("voice.microphone", "Micro casque (HyperX)")
    page.mic_test_card.button.click()
    mic = opened[0]
    assert mic.started and mic.name == "Micro casque (HyperX)" and voice.cancels == 1
    assert page.mic_test_card.button.text() == "Arrêter"
    mic.on_frame(np.full(512, 0.5, dtype=np.float32))
    assert process_events_until(qapp, lambda: page.mic_level.value() == 100)
    page.mic_test_card.button.click()
    assert mic.stopped and page.mic_test_card.button.text() == "Tester"


def test_closing_the_panel_stops_the_mic_test(make):
    window, page, settings, voice, opened = make()
    page.start_mic_test()
    window.close()
    assert opened[0].stopped and not page.mic_testing


def test_mic_test_error(make):
    _, page, *_ = make(mic_fail=True)
    page.start_mic_test()
    assert not page.mic_testing
    assert page.mic_test_card.contentLabel.text().startswith("Impossible d'ouvrir le micro")


def test_voice_settings(make):
    _, page, settings, voice, _ = make()
    page.mode_card.combo.setCurrentIndex(2)
    assert settings.get("voice.mode") == "text"
    page.voice_card.combo.setCurrentIndex(1)
    assert settings.get("voice.fr_voice") == "fr_FR-tom-medium"
    texts = [page.speed_card.combo.itemText(i) for i in range(page.speed_card.combo.count())]
    assert "100 %" in texts
    page.speed_card.combo.setCurrentIndex(texts.index("130 %"))
    assert settings.get("voice.speed") == 130
    page.speak_card.switch.setChecked(False)
    assert settings.get("voice.speak") is False


def test_preview_speaks_a_sample(make):
    _, page, _, voice, _ = make()
    page.preview_card.button.click()
    assert voice.said == ["Bonjour, je suis Willow. Voici ma voix."]


def test_listening_sounds_switch(make):
    _, page, settings, *_ = make()
    assert page.sounds_card.switch.isChecked()
    page.sounds_card.switch.setChecked(False)
    assert settings.get("voice.sounds") is False


# --- 3.1 : écoute permanente --------------------------------------------------------


def test_listening_modes(make):
    _, page, settings, *_ = make()
    combo = page.mode_card.combo
    assert combo.currentIndex() == 0 and not settings.get("voice.wake")
    assert not any(card.isEnabled() for card in page.wake_cards)
    combo.setCurrentIndex(1)  # toujours à l'écoute
    assert settings.get("voice.wake") is True and settings.get("voice.mode") == "hotkey"
    assert all(card.isEnabled() for card in page.wake_cards)
    combo.setCurrentIndex(2)  # texte seulement
    assert settings.get("voice.wake") is False and settings.get("voice.mode") == "text"
    assert not any(card.isEnabled() for card in page.wake_cards)
    combo.setCurrentIndex(0)
    assert settings.get("voice.wake") is False and settings.get("voice.mode") == "hotkey"


def test_always_listening_is_shown_again(make):
    settings = Settings.load(settings_path())
    settings.set("voice.wake", True)
    _, page, *_ = make(settings=settings)
    assert page.mode_card.combo.currentText() == "Toujours à l'écoute : « Willow »"


def test_text_only_from_another_pc_wins(make):
    """voice.mode est synchronisé, voice.wake non : le micro reste fermé."""
    settings = Settings.load(settings_path())
    settings.set("voice.wake", True)
    settings.set("voice.mode", "text")
    _, page, *_ = make(settings=settings)
    assert page.mode_card.combo.currentData() == "text"


def test_wake_settings(make):
    _, page, settings, *_ = make()
    page.mode_card.combo.setCurrentIndex(1)
    assert page.sensitivity_card.combo.currentData() == "medium"
    page.sensitivity_card.combo.setCurrentIndex(2)
    assert settings.get("voice.wake_sensitivity") == "high"
    for card, key, default in ((page.fullscreen_card, "voice.pause_fullscreen", True),
                               (page.wake_animation_card, "voice.wake_animation", True),
                               (page.wake_sound_card, "voice.wake_sound", False),
                               (page.wake_reply_card, "voice.wake_reply", False)):
        assert card.switch.isChecked() is default and settings.get(key) is default
        card.switch.setChecked(not default)
        assert settings.get(key) is not default
