import threading

import numpy as np
import pytest

from tests.conftest import process_events_until
from tests.test_voice_controller import QUIET, SPEECH, FakeMic, FakeSpeaker, FakeTranscriber, fake_vad
from tests.voice_helpers import HAVE_STT, REAL_MODELS, to_16k
from willow.voice import earcons
from willow.voice.controller import VoiceController
from willow.voice.earcons import Earcon, Earcons, duration, sound
from willow.voice.vad import DetectorConfig


@pytest.mark.parametrize("earcon", list(Earcon))
def test_sounds_are_short_soft_and_click_free(earcon):
    audio = sound(earcon)
    assert 0.05 < duration(earcon) < 0.25
    assert np.abs(audio).max() <= earcons.VOLUME + 1e-6
    assert abs(audio[0]) < 0.01 and abs(audio[-1]) < 0.05  # pas de clic


def test_listen_sound_is_shorter_than_a_word():
    assert duration(Earcon.LISTEN) * 1000 < DetectorConfig().min_speech_ms


class FakeStream:
    def __init__(self, sd, **kw):
        self.sd, self.kw = sd, kw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def write(self, data):
        self.sd.written.append((len(data), self.kw["samplerate"]))
        self.sd.done.set()


class FakeSd:
    def __init__(self):
        self.written = []
        self.done = threading.Event()

    def OutputStream(self, **kw):
        return FakeStream(self, **kw)


def test_play_uses_its_own_stream(monkeypatch):
    sd = FakeSd()
    monkeypatch.setattr(earcons, "_sd", lambda: sd)
    assert Earcons(lambda: True).play(Earcon.HEARD)
    assert sd.done.wait(2)
    assert sd.written == [(len(sound(Earcon.HEARD)), earcons.RATE)]


def test_disabled_plays_nothing(monkeypatch):
    sd = FakeSd()
    monkeypatch.setattr(earcons, "_sd", lambda: sd)
    assert not Earcons(lambda: False).play(Earcon.LISTEN)
    assert not sd.done.wait(0.2)


def test_no_audio_output_is_harmless(caplog):
    # conftest interdit les vrais flux : l'erreur est attrapée et notée.
    Earcons._play(Earcon.LISTEN)
    assert "Son d'écoute impossible" in caplog.text


class RecordingEarcons:
    def __init__(self):
        self.played = []

    def play(self, earcon):
        self.played.append(earcon)
        return True


def controller(frames, sounds):
    FakeMic.instances.clear()
    c = VoiceController(FakeTranscriber(), FakeSpeaker(), mic_factory=lambda n, cb: FakeMic(n, cb, frames),
                        vad_factory=lambda: fake_vad, ready=lambda: True, earcons=sounds)
    heard, failed = [], []
    c.heard.connect(heard.append)
    c.failed.connect(failed.append)
    return c, heard, failed


def test_sounds_when_listening_and_heard(qapp):
    sounds = RecordingEarcons()
    c, heard, failed = controller([QUIET] * 10 + [SPEECH] * 30 + [QUIET] * 30, sounds)
    c.listen()
    assert process_events_until(qapp, lambda: heard)
    assert sounds.played == [Earcon.LISTEN, Earcon.HEARD]


def test_sound_when_nothing_heard(qapp):
    sounds = RecordingEarcons()
    c, heard, failed = controller([QUIET] * 250, sounds)
    c.listen()
    assert process_events_until(qapp, lambda: failed)
    assert sounds.played == [Earcon.LISTEN, Earcon.NOTHING]


def test_no_sound_when_cancelled(qapp):
    sounds = RecordingEarcons()
    c, heard, failed = controller(None, sounds)
    c.listen()
    c.cancel()
    process_events_until(qapp, lambda: False, timeout_ms=300)
    assert sounds.played == [Earcon.LISTEN]


@pytest.mark.parametrize("with_sound, expect_heard", [(False, True), (True, False)])
def test_listen_sound_is_not_taken_for_speech(qapp, with_sound, expect_heard):
    """Les blocs joués pendant le son de départ sont ignorés (même s'il revient dans le micro)."""
    frames = [SPEECH] * 6 + [QUIET] * 250
    c, heard, failed = controller(frames, RecordingEarcons() if with_sound else None)
    c.listen()
    assert process_events_until(qapp, lambda: heard or failed)
    assert bool(heard) is expect_heard


@pytest.mark.skipif(not HAVE_STT, reason="modèles de la voix non installés")
@pytest.mark.parametrize("earcon", list(Earcon))
def test_real_detector_does_not_hear_the_sounds_as_speech(earcon):
    from willow.voice.vad import SileroVad

    vad = SileroVad(str(REAL_MODELS / "silero-vad" / "silero_vad.onnx"))
    audio = np.concatenate([to_16k(sound(earcon), earcons.RATE), np.zeros(4096, np.float32)])
    probs = [vad(audio[i:i + 512]) for i in range(0, len(audio) - 511, 512)]
    assert max(probs) < DetectorConfig().start_threshold
