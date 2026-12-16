"""Contrôleur de la voix, avec un faux micro qui « joue » des blocs de son."""

import threading

import numpy as np
import pytest

from tests.conftest import process_events_until
from willow.voice.controller import VoiceController, VoiceState

SPEECH = np.full(512, 0.3, dtype=np.float32)
QUIET = np.zeros(512, dtype=np.float32)
SENTENCE = [QUIET] * 5 + [SPEECH] * 30 + [QUIET] * 30


def fake_vad(frame):
    return 0.9 if frame.max() > 0.1 else 0.0


class FakeMic:
    """Envoie ses blocs depuis un thread, comme le vrai (ou rien si frames=None)."""

    instances = []

    def __init__(self, name, on_frame, frames=None, fail=False):
        self.name, self.on_frame, self.frames, self.fail = name, on_frame, frames, fail
        self.started = self.stopped = False
        FakeMic.instances.append(self)

    def start(self):
        if self.fail:
            raise OSError("micro refusé")
        self.started = True
        if self.frames:
            threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        for frame in self.frames:
            if self.stopped:
                return
            self.on_frame(frame)

    def stop(self):
        self.stopped = True


class FakeTranscriber:
    def __init__(self, text="ouvre Spotify"):
        self.text = text
        self.sounds = []
        self.release = threading.Event()
        self.release.set()

    def transcribe(self, sound):
        self.release.wait(5)
        self.sounds.append(len(sound))
        return self.text

    def warm_up(self):
        pass


class FakeSpeaker:
    """Comme le vrai : stop() n'arrête que la phrase en cours."""

    def __init__(self):
        self.said = []
        self.stopped = 0
        self.block = False  # True : la phrase dure jusqu'à stop()
        self._current = threading.Event()
        self.done = threading.Event()

    def speak(self, text, language):
        current = self._current = threading.Event()
        self.said.append((text, language))
        if self.block:
            current.wait(5)
        self.done.set()

    def stop(self):
        self.stopped += 1
        self._current.set()

    def warm_up(self, language):
        pass


@pytest.fixture
def make(qapp):
    FakeMic.instances.clear()

    def build(frames=SENTENCE, fail=False, ready=True, text="ouvre Spotify"):
        controller = VoiceController(
            FakeTranscriber(text), FakeSpeaker(), microphone_name=lambda: "Casque",
            language=lambda: "fr",
            mic_factory=lambda name, cb: FakeMic(name, cb, frames, fail),
            vad_factory=lambda: fake_vad, ready=lambda: ready)
        events = {"heard": [], "failed": [], "states": [], "levels": []}
        controller.heard.connect(events["heard"].append)
        controller.failed.connect(events["failed"].append)
        controller.state_changed.connect(events["states"].append)
        controller.level.connect(events["levels"].append)
        return controller, events

    return build


def test_listen_hears_a_sentence_and_closes_the_mic(make, qapp):
    controller, events = make()
    assert controller.listen()
    assert process_events_until(qapp, lambda: events["heard"])
    assert events["heard"] == ["ouvre Spotify"]
    mic = FakeMic.instances[0]
    assert mic.name == "Casque" and mic.stopped
    assert events["states"][0] is VoiceState.LISTENING
    assert VoiceState.TRANSCRIBING in events["states"]
    assert events["states"][-1] is VoiceState.IDLE
    assert events["levels"] and max(events["levels"]) > 0.5
    # Seule la phrase (avec un peu de marge) part à la transcription.
    assert controller.transcriber.sounds[0] < len(SENTENCE) * 512


def test_nobody_speaks(make, qapp):
    controller, events = make(frames=[QUIET] * 200)
    controller.listen()
    assert process_events_until(qapp, lambda: events["failed"])
    assert events["failed"] == ["voice.no_speech"] and not events["heard"]
    assert FakeMic.instances[0].stopped


def test_whisper_hears_nothing_useful(make, qapp):
    controller, events = make(text="")
    controller.listen()
    assert process_events_until(qapp, lambda: events["failed"])
    assert events["failed"] == ["voice.not_understood"]


def test_cancel_stops_mic_and_drops_the_result(make, qapp):
    controller, events = make()
    controller.transcriber.release.clear()  # transcription bloquée
    controller.listen()
    assert process_events_until(qapp, lambda: controller.state is VoiceState.TRANSCRIBING)
    controller.cancel()
    controller.transcriber.release.set()
    process_events_until(qapp, lambda: False, timeout_ms=300)
    assert not events["heard"] and controller.state is VoiceState.IDLE


def test_cancel_while_listening(make, qapp):
    controller, events = make(frames=None)  # micro ouvert, personne ne parle encore
    controller.listen()
    assert controller.is_listening
    controller.cancel()
    assert FakeMic.instances[0].stopped and not controller.is_listening


def test_mic_error(make, qapp):
    controller, events = make(fail=True)
    assert not controller.listen()
    qapp.processEvents()
    assert events["failed"] == ["voice.mic_error"]
    assert controller.state is VoiceState.IDLE


def test_not_installed(make, qapp):
    controller, events = make(ready=False)
    assert not controller.listen()
    qapp.processEvents()
    assert events["failed"] == ["voice.not_installed"] and not FakeMic.instances


def test_speak_and_stop(make, qapp):
    controller, events = make()
    controller.speaker.block = True
    controller.speak("Il est 14 h.")
    assert controller.state is VoiceState.SPEAKING
    assert process_events_until(qapp, lambda: controller.speaker.said)
    assert controller.speaker.said == [("Il est 14 h.", "fr")]
    controller.stop_speaking()
    assert controller.speaker.stopped and controller.state is VoiceState.IDLE


def test_speak_ends_by_itself(make, qapp):
    controller, events = make()
    controller.speak("Oui.")
    assert controller.speaker.done.wait(2)
    assert process_events_until(qapp, lambda: controller.state is VoiceState.IDLE)


def test_listening_silences_willow_first(make, qapp):
    """Le micro n'est jamais ouvert pendant que Willow parle."""
    controller, events = make(frames=None)
    controller.speaker.block = True
    controller.speak("Une longue réponse.")
    controller.listen()
    assert controller.speaker.stopped >= 1 and controller.is_listening


def test_speaking_closes_the_mic(make, qapp):
    controller, events = make(frames=None)
    controller.listen()
    controller.speak("Réponse")
    assert FakeMic.instances[0].stopped


def test_empty_text_is_not_spoken(make, qapp):
    controller, events = make()
    controller.speak("")
    assert controller.state is VoiceState.IDLE and not controller.speaker.said
