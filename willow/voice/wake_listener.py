"""Écoute permanente : le micro reste ouvert et attend « Willow ».

Le détecteur de parole (1 % d'un cœur) tourne sans arrêt ; Whisper ne travaille
que sur une phrase complète. Rien n'est écrit : ni le son, ni le texte, ni même
le fait qu'on ait parlé. Une phrase qui ne s'adresse pas à Willow est oubliée.

« Willow » dit seul : le micro, toujours ouvert, est transmis à l'écoute normale
(take()), car la commande est souvent déjà commencée.
"""

from __future__ import annotations

import logging
import queue
import threading
from typing import Callable

import numpy as np
from PySide6.QtCore import QObject, Signal

from willow.voice import audio
from willow.voice.vad import FRAME_MS, DetectorConfig, Phase, UtteranceDetector
from willow.voice.wake import WakeMatcher

log = logging.getLogger("willow.wake")

RETRY_SECONDS = 15.0  # micro absent ou pris : nouvel essai, sans déranger
SILENT_MIC_SECONDS = 5.0  # plus aucun bloc : micro débranché
MAX_LATE_MS = 8_000  # Whisper n'arrive pas à suivre une conversation : on saute
_FOREVER = 1 << 62


class WakeListener(QObject):
    # (commande ou "" si « Willow » seul, son amplifié)
    called = Signal(str, bool)

    def __init__(self, transcriber, matcher: WakeMatcher,
                 microphone_name: Callable[[], str], mic_factory,
                 vad_factory: Callable[[], Callable[[np.ndarray], float]],
                 parent: QObject | None = None):
        super().__init__(parent)
        self._transcriber = transcriber
        self._matcher = matcher
        self._microphone_name = microphone_name
        self._mic_factory = mic_factory
        self._vad_factory = vad_factory
        self._lock = threading.Lock()
        self._stop: threading.Event | None = None  # celui de l'écoute en cours
        self._source: audio.MicSource | None = None
        self._handed = False  # « Willow » seul entendu : le micro attend take()

    @property
    def running(self) -> bool:
        return self._stop is not None

    def start(self) -> None:
        with self._lock:
            if self._stop is not None:
                return
            stop = self._stop = threading.Event()
        log.info("Écoute permanente : en marche")
        threading.Thread(target=self._work, args=(stop, self._microphone_name()),
                         name="voice-wake", daemon=True).start()

    def stop(self) -> None:
        """Ferme le micro tout de suite, même si une phrase est en cours."""
        with self._lock:
            stop, self._stop = self._stop, None
            source, self._source = self._source, None
            self._handed = False
            if stop is not None:
                stop.set()  # sous le verrou : un micro en train de s'ouvrir se refermera
        if stop is None:
            return
        self._close(source)
        log.info("Écoute permanente : arrêtée")

    def take(self) -> audio.MicSource | None:
        """Le micro ouvert, après « Willow » seul (None : écoute arrêtée entre-temps)."""
        with self._lock:
            if not self._handed:
                return None  # vieil appel : ne pas prendre le micro d'une nouvelle écoute
            source, self._source = self._source, None
            self._stop, self._handed = None, False
        return source

    # --- Thread de l'écoute -------------------------------------------------------

    def _work(self, stop: threading.Event, mic_name: str) -> None:
        warned = False
        while not stop.is_set():
            try:
                if self._listen(stop, mic_name):
                    return
            except audio.MicrophoneError as exc:
                if not warned:
                    log.warning("Écoute permanente : micro indisponible (%s)", exc)
                warned = True
            except Exception:
                if not warned:
                    log.exception("Écoute permanente interrompue")
                warned = True
            self._drop_source(stop)
            stop.wait(RETRY_SECONDS)

    def _listen(self, stop: threading.Event, mic_name: str) -> bool:
        """Écoute jusqu'à l'arrêt ou « Willow » seul (True) ; False : micro muet."""
        detector = UtteranceDetector(self._vad_factory(),
                                     DetectorConfig(no_speech_timeout_ms=_FOREVER))
        frames: queue.Queue = queue.Queue()
        mic = self._mic_factory(mic_name, frames.put)
        mic.start()
        with self._lock:
            stopped = stop.is_set()
            if not stopped:
                self._source = audio.MicSource(mic, frames)
        if stopped:
            mic.stop()
            return True

        silent = 0.0
        while not stop.is_set():
            try:
                frame = frames.get(timeout=0.2)
            except queue.Empty:
                silent += 0.2
                if silent >= SILENT_MIC_SECONDS:
                    return False
                continue
            silent = 0.0
            phase = detector.feed(frame)
            if phase in (Phase.WAITING, Phase.SPEAKING):
                continue
            sound = detector.audio()
            detector.reset()
            # Trop long pour une commande (télé, conversation) : pas la peine de transcrire.
            if phase is not Phase.DONE:
                continue
            if self._heard(stop, sound):
                return True
            if frames.qsize() * FRAME_MS > MAX_LATE_MS:
                while not frames.empty():
                    frames.get_nowait()
        return True

    def _heard(self, stop: threading.Event, sound: np.ndarray) -> bool:
        """Transcrit une phrase. True : « Willow » seul, le micro attend take()."""
        louder = audio.boost_quiet(sound, logging.DEBUG)
        call = self._matcher.match(self._transcriber.transcribe_ambient(louder))
        if call is None:
            return False
        with self._lock:
            if stop.is_set():
                return False
            self._handed = call.alone
        self.called.emit(call.text, louder is not sound)
        return call.alone

    def _drop_source(self, stop: threading.Event) -> None:
        with self._lock:
            if self._stop is not stop:
                return  # stop() s'en est déjà occupé
            source, self._source = self._source, None
        self._close(source)

    @staticmethod
    def _close(source: audio.MicSource | None) -> None:
        if source is None:
            return
        try:
            source.close()
        except Exception:
            log.exception("Fermeture du micro impossible")
