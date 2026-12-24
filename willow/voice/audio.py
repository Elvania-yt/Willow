"""Micro : liste des micros et capture en 16 kHz mono.

On passe par l'API MME de Windows (celle par défaut de PortAudio) : elle
accepte 16 kHz sur tous les micros et convertit elle-même. Le son n'est
jamais écrit sur le disque : chaque bloc de 32 ms est donné à un rappel,
puis oublié.
"""

from __future__ import annotations

import logging
import math
import queue
import threading
from dataclasses import dataclass
from typing import Callable

import numpy as np

log = logging.getLogger("willow.audio")

SAMPLE_RATE = 16_000
# Une phrase plus faible que QUIET_RMS (micro lointain ou réglé très bas dans
# Windows) est amplifiée jusqu'à ce niveau, de MAX_GAIN fois au plus.
QUIET_RMS = 0.02  # environ -34 dB
MAX_GAIN = 100.0
FRAME = 512  # 32 ms : taille attendue par le détecteur de parole Silero


@dataclass(frozen=True)
class MicDevice:
    index: int
    name: str
    is_default: bool = False


def _sd():
    import sounddevice

    return sounddevice


def list_microphones() -> list[MicDevice]:
    """Micros de l'API par défaut (MME), sans doublon et sans le « mappeur »."""
    sd = _sd()
    try:
        devices = sd.query_devices()
        default_api = sd.default.hostapi
        default_input = sd.default.device[0]
    except Exception:  # PortAudio absent ou carte son en panne
        log.exception("Liste des micros indisponible")
        return []
    mics, seen = [], set()
    for index, device in enumerate(devices):
        if device["max_input_channels"] <= 0 or device["hostapi"] != default_api:
            continue
        name = str(device["name"]).strip()
        if name in seen or "mappeur" in name.lower() or "mapper" in name.lower():
            continue
        seen.add(name)
        mics.append(MicDevice(index, name, index == default_input))
    return mics


def find_microphone(name: str) -> int | None:
    """Index du micro choisi dans les réglages ; None : micro par défaut de Windows."""
    if not name:
        return None
    for mic in list_microphones():
        if mic.name == name:
            return mic.index
    log.warning("Micro choisi introuvable : micro par défaut utilisé")
    return None


def level(frame: np.ndarray) -> float:
    """Volume d'un bloc, de 0 (silence) à 1 (fort), sur une échelle en décibels."""
    rms = float(np.sqrt(np.mean(np.square(frame, dtype=np.float64)))) if len(frame) else 0.0
    if rms <= 1e-5:
        return 0.0
    db = 20 * math.log10(rms)  # -100 dB … 0 dB
    return max(0.0, min(1.0, (db + 60) / 50))  # -60 dB → 0, -10 dB → 1


def boost_quiet(sound: np.ndarray, log_level: int = logging.INFO) -> np.ndarray:
    """Amplifie une phrase trop faible pour être transcrite. À n'appeler que sur
    de la parole confirmée par le détecteur, jamais sur du simple bruit."""
    rms = float(np.sqrt(np.mean(np.square(sound, dtype=np.float64)))) if len(sound) else 0.0
    if rms <= 0 or rms >= QUIET_RMS:
        return sound
    gain = min(QUIET_RMS / rms, MAX_GAIN)
    log.log(log_level, "Micro très faible : son amplifié (%.0f dB)", 20 * math.log10(gain))
    return np.clip(sound * gain, -1.0, 1.0).astype(np.float32)


class MicrophoneError(Exception):
    pass


@dataclass
class MicSource:
    """Un micro déjà ouvert et les blocs qu'il a captés : passé de l'écoute permanente
    à l'écoute d'une phrase, sans perdre le début de la commande."""

    mic: Microphone
    frames: queue.Queue

    def close(self) -> None:
        self.mic.stop()


class Microphone:
    """Capture : on_frame(bloc float32 de 512 échantillons) depuis un thread audio."""

    def __init__(self, device_name: str, on_frame: Callable[[np.ndarray], None]):
        self._device_name = device_name
        self._on_frame = on_frame
        self._stream = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        with self._lock:
            if self._stream is not None:
                return
            sd = _sd()
            try:
                stream = sd.InputStream(
                    samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=FRAME,
                    device=find_microphone(self._device_name), callback=self._callback,
                )
                stream.start()
            except Exception as exc:  # micro débranché, refusé par Windows…
                raise MicrophoneError(type(exc).__name__) from exc
            self._stream = stream

    def _callback(self, indata, frames, time_info, status) -> None:
        try:
            self._on_frame(indata[:, 0].copy())
        except Exception:
            log.exception("Erreur dans le traitement du son")

    def stop(self) -> None:
        with self._lock:
            stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                log.exception("Arrêt du micro")
