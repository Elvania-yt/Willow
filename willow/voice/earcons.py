"""Petits sons d'écoute : « je t'écoute », « je t'ai entendu », « rien entendu ».

Fabriqués en mémoire (quelques notes douces), joués sur un flux à part pour
ne jamais couper une réponse parlée. Le son de départ dure moins que le
minimum de parole du détecteur, et ses blocs sont ignorés par l'écoute.
"""

from __future__ import annotations

import logging
import threading
from enum import Enum
from functools import cache
from typing import Callable

import numpy as np

log = logging.getLogger("willow.earcons")

RATE = 22_050
VOLUME = 0.18


class Earcon(Enum):
    LISTEN = "listen"  # deux notes qui montent
    HEARD = "heard"  # une note brève
    NOTHING = "nothing"  # deux notes qui descendent


_NOTES = {
    Earcon.LISTEN: ((660.0, 0.055), (880.0, 0.075)),
    Earcon.HEARD: ((784.0, 0.07),),
    Earcon.NOTHING: ((660.0, 0.07), (494.0, 0.09)),
}


def _note(freq: float, seconds: float) -> np.ndarray:
    t = np.arange(int(RATE * seconds)) / RATE
    wave = np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(4 * np.pi * freq * t)
    # Attaque et chute douces : pas de clic.
    envelope = np.minimum(1.0, t / 0.008) * np.exp(-t / (seconds * 0.6))
    return (wave * envelope).astype(np.float32)


@cache
def sound(earcon: Earcon) -> np.ndarray:
    parts = [_note(f, d) for f, d in _NOTES[earcon]]
    audio = np.concatenate(parts)
    return (audio / np.abs(audio).max() * VOLUME).astype(np.float32)


def duration(earcon: Earcon) -> float:
    return len(sound(earcon)) / RATE


def _sd():
    import sounddevice

    return sounddevice


class Earcons:
    """Joue les sons si le réglage est activé ; jamais bloquant, jamais d'erreur."""

    def __init__(self, enabled: Callable[[], bool] = lambda: True):
        self._enabled = enabled

    def play(self, earcon: Earcon, always: bool = False) -> bool:
        """always : son demandé par un autre réglage (signal de réveil)."""
        if not (always or self._enabled()):
            return False
        threading.Thread(target=self._play, args=(earcon,), name="voice-earcon",
                         daemon=True).start()
        return True

    @staticmethod
    def _play(earcon: Earcon) -> None:
        try:
            sd = _sd()
            with sd.OutputStream(samplerate=RATE, channels=1, dtype="float32") as stream:
                stream.write(sound(earcon))
        except Exception as exc:  # pas de sortie audio : tant pis, la barre suffit
            log.warning("Son d'écoute impossible (%s)", type(exc).__name__)
