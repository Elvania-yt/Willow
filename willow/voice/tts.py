"""Réponses parlées : texte → voix.

Piper (voix neuronales locales) si ses modèles sont là, sinon la voix
intégrée de Windows (SAPI). Aucun son n'est jamais écrit sur le disque.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Callable

import numpy as np

from willow.voice import models

log = logging.getLogger("willow.tts")

SPEED_MIN, SPEED_MAX = 50, 200
FR_VOICES = ("fr_FR-siwis-medium", "fr_FR-tom-medium")


def voice_for(language: str, fr_voice: str) -> str:
    """Identifiant du modèle Piper à utiliser pour cette langue."""
    if language == "fr":
        return fr_voice if fr_voice in FR_VOICES else models.DEFAULT_VOICES["fr"]
    return models.DEFAULT_VOICES["en"]


def spoken_label(label: str) -> str:
    """Option d'une liste, dite à voix haute : sans chemin de dossier."""
    name, _, detail = label.partition(" — ")
    if not detail or "\\" in detail or "/" in detail:
        return name.strip()
    return f"{name.strip()}, {detail.strip()}"


def spoken_text(text: str, labels: list[str] | None = None) -> str:
    """Texte d'une réponse, prêt à être dit (liste numérotée comprise)."""
    text = re.sub(r"\s+", " ", text or "").strip()
    if labels:
        items = " ; ".join(f"{i}, {spoken_label(label)}" for i, label in enumerate(labels, 1))
        text = f"{text} {items}." if text else items
    return text


class Speaker:
    """Interface : speak(texte, langue) bloque jusqu'à la fin ou stop()."""

    def speak(self, text: str, language: str) -> None:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError

    def warm_up(self, language: str) -> None:
        """Chargement anticipé (facultatif)."""


def _sd():
    import sounddevice as sd

    return sd


class PiperSpeaker(Speaker):
    def __init__(self, fr_voice: Callable[[], str] = lambda: models.DEFAULT_VOICES["fr"],
                 speed: Callable[[], int] = lambda: 100):
        self._fr_voice = fr_voice
        self._speed = speed
        self._voices: dict[str, object] = {}
        self._lock = threading.Lock()
        self._play_lock = threading.Lock()  # une seule lecture à la fois
        self._stop = threading.Event()

    @staticmethod
    def available(language: str, fr_voice: str) -> bool:
        voice = models.model(voice_for(language, fr_voice))
        return voice is not None and models.is_installed(voice)

    def _voice(self, language: str):
        voice_id = voice_for(language, self._fr_voice())
        with self._lock:
            if voice_id not in self._voices:
                from piper_tts import PiperVoice

                m = models.model(voice_id)
                started = time.monotonic()
                self._voices[voice_id] = PiperVoice.load(str(models.file_path(m, f"{voice_id}.onnx")))
                log.info("Voix %s chargée en %.1f s", voice_id, time.monotonic() - started)
            return self._voices[voice_id]

    def warm_up(self, language: str) -> None:
        self._voice(language)

    def synthesize(self, text: str, language: str) -> tuple[np.ndarray, int]:
        """Son de la phrase (float32 mono) et sa fréquence, en mémoire."""
        from piper_tts import SynthesisConfig

        speed = max(SPEED_MIN, min(SPEED_MAX, int(self._speed())))
        config = SynthesisConfig(length_scale=100 / speed)
        chunks = list(self._voice(language).synthesize(text, config))
        if not chunks:
            return np.zeros(0, dtype=np.float32), 22_050
        audio = np.concatenate([c.audio_float_array for c in chunks]).astype(np.float32)
        return audio, chunks[0].sample_rate

    def speak(self, text: str, language: str) -> None:
        stop = self._stop = threading.Event()  # propre à cette phrase
        audio, rate = self.synthesize(text, language)
        if stop.is_set() or not len(audio):
            return
        sd = _sd()
        with self._play_lock:
            if stop.is_set():
                return
            sd.play(audio, rate)
            try:
                deadline = time.monotonic() + len(audio) / rate + 2
                while not stop.wait(0.05):
                    if not sd.get_stream().active or time.monotonic() > deadline:
                        break
            finally:
                sd.stop()

    def stop(self) -> None:
        self._stop.set()


class SapiSpeaker(Speaker):
    """Voix intégrée de Windows : repli si les voix Piper ne sont pas là."""

    SVSF_ASYNC, SVSF_PURGE = 1, 2

    def __init__(self, speed: Callable[[], int] = lambda: 100):
        self._speed = speed
        self._stop = threading.Event()

    def speak(self, text: str, language: str) -> None:
        import pythoncom
        import win32com.client

        stop = self._stop = threading.Event()
        pythoncom.CoInitialize()
        try:
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            self._pick_voice(voice, language)
            # Vitesse SAPI : -10..10 ; 100 % = 0.
            voice.Rate = max(-10, min(10, round((int(self._speed()) - 100) / 10)))
            voice.Speak(text, self.SVSF_ASYNC)
            while not voice.WaitUntilDone(50):
                if stop.is_set():
                    voice.Speak("", self.SVSF_ASYNC | self.SVSF_PURGE)
                    break
        finally:
            pythoncom.CoUninitialize()

    @staticmethod
    def _pick_voice(voice, language: str) -> None:
        lcid = "40C" if language == "fr" else "409"  # français / anglais (États-Unis)
        tokens = voice.GetVoices(f"Language={lcid}")
        if tokens.Count:
            voice.Voice = tokens.Item(0)

    def stop(self) -> None:
        self._stop.set()


class AutoSpeaker(Speaker):
    """Piper quand sa voix est installée, sinon SAPI."""

    def __init__(self, fr_voice: Callable[[], str], speed: Callable[[], int]):
        self._fr_voice = fr_voice
        self.piper = PiperSpeaker(fr_voice, speed)
        self.sapi = SapiSpeaker(speed)
        self._current: Speaker | None = None

    def _pick(self, language: str) -> Speaker:
        return self.piper if PiperSpeaker.available(language, self._fr_voice()) else self.sapi

    def warm_up(self, language: str) -> None:
        if self._pick(language) is self.piper:
            self.piper.warm_up(language)

    def speak(self, text: str, language: str) -> None:
        speaker = self._pick(language)
        self._current = speaker
        try:
            speaker.speak(text, language)
        except Exception:
            if speaker is self.sapi:
                raise
            log.exception("Voix Piper en panne : voix de Windows à la place")
            self._current = self.sapi
            self.sapi.speak(text, language)

    def stop(self) -> None:
        self.piper.stop()
        self.sapi.stop()
