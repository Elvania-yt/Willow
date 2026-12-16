import numpy as np
import pytest

from tests.voice_helpers import HAVE_STT, HAVE_VOICES, REAL_MODELS, say
from willow.voice.vad import FRAME_MS, DetectorConfig, Phase, SileroVad, UtteranceDetector

SPEECH = np.full(512, 0.3, dtype=np.float32)
QUIET = np.zeros(512, dtype=np.float32)


def fake_vad(frame):
    return 0.9 if frame.max() > 0.1 else 0.0


def feed(detector, frames):
    phase = None
    for frame in frames:
        phase = detector.feed(frame)
    return phase


def test_sentence_is_detected_with_preroll_and_trimmed_silence():
    detector = UtteranceDetector(fake_vad)
    assert feed(detector, [QUIET] * 20) is Phase.WAITING
    assert feed(detector, [SPEECH] * 40) is Phase.SPEAKING
    silence_frames = -(-DetectorConfig().end_silence_ms // FRAME_MS)  # arrondi au-dessus
    assert feed(detector, [QUIET] * silence_frames) is Phase.DONE
    sound = detector.audio()
    speech_samples = int((sound > 0.1).sum())
    assert speech_samples == 40 * 512
    # Un peu de silence avant (pré-écoute) et après, pas tout le silence de fin.
    assert len(sound) < (40 + 11 + silence_frames) * 512
    assert len(sound) > 40 * 512


def test_short_click_does_not_start_a_sentence():
    detector = UtteranceDetector(fake_vad)
    assert feed(detector, [SPEECH] * 2 + [QUIET] * 10) is Phase.WAITING


def test_nobody_speaks():
    detector = UtteranceDetector(fake_vad)
    frames = DetectorConfig().no_speech_timeout_ms // FRAME_MS + 1
    assert feed(detector, [QUIET] * frames) is Phase.NO_SPEECH
    assert len(detector.audio()) == 0


def test_endless_talk_is_cut_but_kept():
    detector = UtteranceDetector(fake_vad, DetectorConfig(max_ms=2000))
    assert feed(detector, [SPEECH] * 200) is Phase.TOO_LONG
    assert len(detector.audio()) >= 2000 * 16


def test_short_pause_inside_a_sentence_does_not_end_it():
    detector = UtteranceDetector(fake_vad)
    assert feed(detector, [SPEECH] * 20 + [QUIET] * 10 + [SPEECH] * 10) is Phase.SPEAKING


@pytest.mark.skipif(not (HAVE_STT and HAVE_VOICES), reason="modèles de la voix non installés")
def test_real_silero_finds_synthetic_speech():
    vad = SileroVad(str(REAL_MODELS / "silero-vad" / "silero_vad.onnx"))
    speech = say("Quelle heure est-il ?")
    rng = np.random.default_rng(0)
    noise = (rng.standard_normal(16_000) * 0.003).astype(np.float32)
    sound = np.concatenate([noise, speech, noise, noise])
    detector = UtteranceDetector(vad)
    phase = None
    for start in range(0, len(sound) - 511, 512):
        phase = detector.feed(sound[start:start + 512])
        if phase is Phase.DONE:
            break
    assert phase is Phase.DONE
    heard = len(detector.audio()) / 16_000
    assert abs(heard - len(speech) / 16_000) < 0.8
