import numpy as np
import pytest

from willow.voice import audio
from willow.voice.audio import Microphone, MicrophoneError, level


class FakeSd:
    def __init__(self):
        self.default = type("D", (), {"hostapi": 0, "device": (1, 3)})()
        self.devices = [
            {"name": "Mappeur de sons Microsoft - Input", "max_input_channels": 2, "hostapi": 0},
            {"name": "Microphone (K66)", "max_input_channels": 1, "hostapi": 0},
            {"name": "Micro casque (HyperX)", "max_input_channels": 1, "hostapi": 0},
            {"name": "Haut-parleurs", "max_input_channels": 0, "hostapi": 0},
            {"name": "Microphone (K66)", "max_input_channels": 1, "hostapi": 1},
            {"name": "Microphone (K66)", "max_input_channels": 1, "hostapi": 0},
        ]
        self.streams = []

    def query_devices(self):
        return self.devices

    def InputStream(self, **kw):
        stream = FakeStream(kw)
        self.streams.append(stream)
        return stream


class FakeStream:
    def __init__(self, kw):
        self.kw = kw
        self.started = self.closed = False

    def start(self):
        self.started = True

    def stop(self):
        self.started = False

    def close(self):
        self.closed = True


@pytest.fixture
def sd(monkeypatch):
    fake = FakeSd()
    monkeypatch.setattr(audio, "_sd", lambda: fake)
    monkeypatch.setattr(audio, "list_microphones", REAL_LIST)
    return fake


REAL_LIST = audio.list_microphones  # importé avant que conftest ne le remplace


def test_microphones_of_default_api_without_duplicates_or_mapper(sd):
    mics = audio.list_microphones()
    assert [(m.index, m.name, m.is_default) for m in mics] == [
        (1, "Microphone (K66)", True), (2, "Micro casque (HyperX)", False)]


def test_find_microphone(sd):
    assert audio.find_microphone("") is None
    assert audio.find_microphone("Micro casque (HyperX)") == 2
    assert audio.find_microphone("Micro débranché") is None  # repli : micro par défaut


def test_broken_audio_gives_empty_list(monkeypatch):
    class Broken:
        def query_devices(self):
            raise RuntimeError("PortAudio absent")

    monkeypatch.setattr(audio, "_sd", lambda: Broken())
    assert REAL_LIST() == []


def test_microphone_opens_16k_mono_on_chosen_device(sd):
    frames = []
    mic = Microphone("Micro casque (HyperX)", frames.append)
    mic.start()
    stream = sd.streams[0]
    assert stream.started and mic.running
    assert stream.kw["samplerate"] == 16000 and stream.kw["channels"] == 1
    assert stream.kw["blocksize"] == 512 and stream.kw["device"] == 2
    stream.kw["callback"](np.ones((512, 1), dtype=np.float32), 512, None, None)
    assert len(frames) == 1 and frames[0].shape == (512,)
    mic.stop()
    assert stream.closed and not mic.running


def test_microphone_error_is_reported(monkeypatch):
    class Refused:
        def InputStream(self, **kw):
            raise OSError("accès refusé")

    monkeypatch.setattr(audio, "_sd", lambda: Refused())
    monkeypatch.setattr(audio, "find_microphone", lambda name: None)
    with pytest.raises(MicrophoneError):
        Microphone("", lambda f: None).start()


def test_real_sounddevice_streams_are_blocked_in_tests():
    import sounddevice

    with pytest.raises(AssertionError):
        sounddevice.InputStream(samplerate=16000)
    with pytest.raises(AssertionError):
        sounddevice.play(np.zeros(10), 16000)


def test_level_scale():
    assert level(np.zeros(512, dtype=np.float32)) == 0.0
    assert level(np.full(512, 1e-4, dtype=np.float32)) == 0.0  # -80 dB
    assert level(np.full(512, 0.5, dtype=np.float32)) == 1.0
    middle = level(np.full(512, 0.01, dtype=np.float32))  # -40 dB
    assert 0.3 < middle < 0.5
    assert level(np.zeros(0, dtype=np.float32)) == 0.0


def test_quiet_speech_is_boosted_and_normal_speech_untouched():
    import numpy as np

    from willow.voice.audio import MAX_GAIN, QUIET_RMS, boost_quiet

    tone = np.sin(np.linspace(0, 400, 16_000)).astype(np.float32)
    quiet = tone * 0.001
    boosted = boost_quiet(quiet)
    assert np.sqrt(np.mean(boosted ** 2)) == pytest.approx(QUIET_RMS, rel=0.01)
    loud = tone * 0.3
    assert boost_quiet(loud) is loud
    tiny = tone * 1e-6
    assert np.abs(boost_quiet(tiny)).max() <= 1e-6 * MAX_GAIN * 1.01  # gain plafonné
    assert len(boost_quiet(np.zeros(0, np.float32))) == 0
    assert not boost_quiet(np.zeros(512, np.float32)).any()
