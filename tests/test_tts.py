import threading
import time

import numpy as np
import pytest

from tests.voice_helpers import needs_models, real_models  # noqa: F401 (fixture)
from willow.voice import tts
from willow.voice.tts import AutoSpeaker, PiperSpeaker, spoken_label, spoken_text, voice_for


def test_voice_for_language():
    assert voice_for("fr", "fr_FR-tom-medium") == "fr_FR-tom-medium"
    assert voice_for("fr", "inconnue") == "fr_FR-siwis-medium"
    assert voice_for("en", "fr_FR-tom-medium") == "en_US-lessac-medium"


def test_spoken_labels_skip_folders():
    assert spoken_label(r"CV 2026.pdf — Documents\Admin") == "CV 2026.pdf"
    assert spoken_label("Appeler maman — demain à 18 h") == "Appeler maman, demain à 18 h"
    assert spoken_label("Spotify") == "Spotify"


def test_spoken_text_reads_numbered_choices():
    text = spoken_text("Lequel ?", ["Word", r"Facture.pdf — Documents\Factures"])
    assert text == "Lequel ? 1, Word ; 2, Facture.pdf."
    assert spoken_text("  Il est\n14 h 30. ") == "Il est 14 h 30."


class FakeStream:
    def __init__(self):
        self.active = True


class FakeSd:
    def __init__(self):
        self.played = []
        self.stream = FakeStream()
        self.stopped = 0

    def play(self, audio, rate):
        self.played.append((len(audio), rate))
        self.stream.active = True

    def get_stream(self):
        return self.stream

    def stop(self):
        self.stopped += 1
        self.stream.active = False


@pytest.fixture
def fake_sd(monkeypatch):
    sd = FakeSd()
    monkeypatch.setattr(tts, "_sd", lambda: sd)
    return sd


def test_piper_speak_plays_and_can_be_stopped(fake_sd, monkeypatch):
    speaker = PiperSpeaker()
    monkeypatch.setattr(speaker, "synthesize",
                        lambda text, lang: (np.ones(22_050 * 5, dtype=np.float32), 22_050))
    thread = threading.Thread(target=speaker.speak, args=("Bonjour", "fr"))
    thread.start()
    time.sleep(0.15)
    assert thread.is_alive() and fake_sd.played == [(22_050 * 5, 22_050)]
    speaker.stop()
    thread.join(2)
    assert not thread.is_alive() and fake_sd.stopped == 1


def test_piper_speak_ends_with_playback(fake_sd, monkeypatch):
    speaker = PiperSpeaker()
    monkeypatch.setattr(speaker, "synthesize",
                        lambda text, lang: (np.ones(100, dtype=np.float32), 22_050))
    fake_sd.stream.active = False
    original = fake_sd.play
    fake_sd.play = lambda a, r: (original(a, r), setattr(fake_sd.stream, "active", False))
    speaker.speak("Oui", "fr")  # ne bloque pas
    assert fake_sd.stopped == 1


def test_auto_speaker_falls_back_to_windows_voice(monkeypatch):
    speaker = AutoSpeaker(lambda: "fr_FR-siwis-medium", lambda: 100)
    said = []
    monkeypatch.setattr(speaker.sapi, "speak", lambda text, lang: said.append((text, lang)))
    speaker.speak("Bonjour", "fr")  # modèles absents (dossier de test vide)
    assert said == [("Bonjour", "fr")]


def test_auto_speaker_uses_windows_voice_if_piper_breaks(monkeypatch):
    speaker = AutoSpeaker(lambda: "fr_FR-siwis-medium", lambda: 100)
    monkeypatch.setattr(PiperSpeaker, "available", staticmethod(lambda lang, voice: True))

    def broken(text, lang):
        raise RuntimeError("voix abîmée")

    said = []
    monkeypatch.setattr(speaker.piper, "speak", broken)
    monkeypatch.setattr(speaker.sapi, "speak", lambda text, lang: said.append(text))
    speaker.speak("Bonjour", "fr")
    assert said == ["Bonjour"]


@needs_models
@pytest.mark.parametrize("language, voice", [("fr", "fr_FR-siwis-medium"),
                                             ("fr", "fr_FR-tom-medium"), ("en", "")])
def test_real_synthesis_in_memory(real_models, language, voice):
    speed = {"value": 100}
    speaker = PiperSpeaker(lambda: voice, lambda: speed["value"])
    normal, rate = speaker.synthesize("Bonjour, je suis Willow.", language)
    assert rate in (22_050, 44_100) and len(normal) > rate * 0.8
    assert np.abs(normal).max() > 0.05
    speed["value"] = 150
    fast, _ = speaker.synthesize("Bonjour, je suis Willow.", language)
    assert len(fast) < len(normal) * 0.85
