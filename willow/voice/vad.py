"""Détection de la parole : quand la phrase commence, quand elle finit.

Silero VAD (ONNX) donne, pour chaque bloc de 32 ms, la probabilité qu'on y
parle. UtteranceDetector en déduit une phrase complète : il garde un peu de
son avant le début (pour ne pas couper la première syllabe) et s'arrête
après un court silence.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable

import numpy as np

from willow.voice.audio import FRAME, SAMPLE_RATE

FRAME_MS = FRAME * 1000 // SAMPLE_RATE  # 32


class SileroVad:
    def __init__(self, model_path: str):
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = 1  # minuscule : un cœur suffit
        options.inter_op_num_threads = 1
        self._session = ort.InferenceSession(model_path, options,
                                             providers=["CPUExecutionProvider"])
        self._sr = np.array(SAMPLE_RATE, dtype=np.int64)
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros(64, dtype=np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        # Silero v5 attend 64 échantillons du bloc précédent devant les 512 nouveaux.
        chunk = np.concatenate([self._context, frame.astype(np.float32)])[None, :]
        out, self._state = self._session.run(
            None, {"input": chunk, "state": self._state, "sr": self._sr})
        self._context = frame[-64:].astype(np.float32)
        return float(out[0][0])


class Phase(Enum):
    WAITING = "waiting"  # pas encore de parole
    SPEAKING = "speaking"
    DONE = "done"  # phrase complète
    NO_SPEECH = "no_speech"  # personne n'a parlé à temps
    TOO_LONG = "too_long"  # phrase coupée à la durée maximale (gardée quand même)


@dataclass
class DetectorConfig:
    start_threshold: float = 0.5
    end_threshold: float = 0.35
    min_speech_ms: int = 160  # un « oui » bref passe, un clic de souris non
    end_silence_ms: int = 700
    preroll_ms: int = 320
    max_ms: int = 12_000
    no_speech_timeout_ms: int = 6_000


class UtteranceDetector:
    """Assemble les blocs d'une phrase. feed() renvoie la phase après ce bloc."""

    def __init__(self, vad: Callable[[np.ndarray], float],
                 config: DetectorConfig | None = None):
        self._vad = vad
        self.config = config or DetectorConfig()
        self.reset()

    def reset(self) -> None:
        if hasattr(self._vad, "reset"):
            self._vad.reset()
        self.phase = Phase.WAITING
        self._frames: list[np.ndarray] = []
        self._preroll: list[np.ndarray] = []
        self._waited = 0
        self._speech_run = 0
        self._silence = 0
        self._speech_total = 0

    def feed(self, frame: np.ndarray) -> Phase:
        if self.phase in (Phase.DONE, Phase.NO_SPEECH, Phase.TOO_LONG):
            return self.phase
        c = self.config
        prob = self._vad(frame)
        if self.phase is Phase.WAITING:
            self._preroll.append(frame)
            self._preroll = self._preroll[-(c.preroll_ms // FRAME_MS + 1):]
            self._waited += FRAME_MS
            self._speech_run = self._speech_run + FRAME_MS if prob >= c.start_threshold else 0
            if self._speech_run >= c.min_speech_ms:
                self.phase = Phase.SPEAKING
                self._frames = list(self._preroll)
                self._speech_total = self._speech_run
            elif self._waited >= c.no_speech_timeout_ms:
                self.phase = Phase.NO_SPEECH
            return self.phase

        self._frames.append(frame)
        if prob < c.end_threshold:
            self._silence += FRAME_MS
        else:
            self._silence = 0
            self._speech_total += FRAME_MS
        if self._silence >= c.end_silence_ms:
            self.phase = Phase.DONE
        elif len(self._frames) * FRAME_MS >= c.max_ms:
            self.phase = Phase.TOO_LONG
        return self.phase

    def audio(self) -> np.ndarray:
        """La phrase entendue (sans le long silence final)."""
        if not self._frames:
            return np.zeros(0, dtype=np.float32)
        keep = len(self._frames) - max(0, self._silence // FRAME_MS - 6)  # ~200 ms de marge
        return np.concatenate(self._frames[:keep]).astype(np.float32)
