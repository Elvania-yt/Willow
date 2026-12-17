"""Aides des tests de la voix : vrais modèles (s'ils sont installés) et voix de synthèse.

Jamais de micro ni de haut-parleurs : les phrases « dites » sont fabriquées
par Piper en mémoire, puis données à Whisper.
"""

from __future__ import annotations

import os
from functools import cache
from pathlib import Path

import numpy as np
import pytest

from willow.voice import models

REAL_MODELS = Path(os.environ.get("APPDATA", "")) / "Willow" / "models"


def _installed(model_id: str) -> bool:
    m = models.model(model_id)
    return all((REAL_MODELS / m.id / f.target).is_file()
               and (REAL_MODELS / m.id / f.target).stat().st_size == f.size for f in m.files)


HAVE_STT = _installed("whisper-small") and _installed("silero-vad")
HAVE_VOICES = all(_installed(v.id) for v in models.VOICES)

needs_models = pytest.mark.skipif(not (HAVE_STT and HAVE_VOICES),
                                  reason="modèles de la voix non installés")


@pytest.fixture
def real_models(monkeypatch):
    """Les modèles déjà téléchargés sur ce PC (lecture seule)."""
    monkeypatch.setattr(models, "models_dir", lambda: REAL_MODELS)
    return REAL_MODELS


@cache
def _piper(voice_id: str):
    from piper_tts import PiperVoice

    return PiperVoice.load(str(REAL_MODELS / voice_id / f"{voice_id}.onnx"))


def to_16k(audio: np.ndarray, rate: int) -> np.ndarray:
    count = int(len(audio) * 16_000 / rate)
    return np.interp(np.linspace(0, len(audio) - 1, count), np.arange(len(audio)),
                     audio).astype(np.float32)


@cache
def say(text: str, voice_id: str = "fr_FR-siwis-medium") -> np.ndarray:
    """Phrase de synthèse, en 16 kHz mono float32 (comme le micro)."""
    from piper_tts import SynthesisConfig

    # Sans le bruit aléatoire de Piper : la même phrase donne toujours le même son,
    # donc les tests ne changent pas d'un lancement à l'autre.
    config = SynthesisConfig(noise_scale=0.0, noise_w_scale=0.0)
    chunks = list(_piper(voice_id).synthesize(text, config))
    audio = np.concatenate([c.audio_float_array for c in chunks]).astype(np.float32)
    return to_16k(audio, chunks[0].sample_rate)


@cache
def whisper():
    from willow.voice.stt import WhisperTranscriber

    transcriber = WhisperTranscriber()
    # Chargement avec le vrai dossier, une seule fois pour toute la session.
    saved = models.models_dir
    models.models_dir = lambda: REAL_MODELS
    try:
        transcriber.warm_up()
    finally:
        models.models_dir = saved
    return transcriber
