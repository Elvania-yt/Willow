"""Chef d'orchestre de la voix : écouter une phrase, la transcrire, parler.

Le micro n'est ouvert que pendant une écoute demandée (raccourci, ou « Willow »
si l'écoute permanente est activée : wake_listener.py), jamais pendant que
Willow parle. Le son reste en mémoire : rien sur le disque, rien
dans le journal (seulement des durées).

Tout le travail lourd tourne dans des threads ; les résultats arrivent dans le
thread de l'interface par des signaux Qt. Chaque écoute porte un numéro :
une écoute annulée ou remplacée ne publie jamais son résultat.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from enum import Enum
from typing import Callable

import numpy as np
from PySide6.QtCore import QObject, Signal

from willow.voice import audio, models
from willow.voice.earcons import Earcon, Earcons, duration
from willow.voice.stt import Transcriber, WhisperTranscriber
from willow.voice.tts import Speaker
from willow.voice.vad import Phase, SileroVad, UtteranceDetector
from willow.voice.wake import WakeMatcher
from willow.voice.wake_listener import WakeListener

log = logging.getLogger("willow.voice")


class VoiceState(Enum):
    IDLE = "idle"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    SPEAKING = "speaking"


class VoiceController(QObject):
    state_changed = Signal(object)  # VoiceState
    level = Signal(float)  # 0..1, pendant l'écoute
    heard = Signal(str)  # phrase transcrite (non vide)
    failed = Signal(str)  # clé de texte : voice.no_speech, voice.mic_error…

    def __init__(self, transcriber: Transcriber, speaker: Speaker,
                 microphone_name: Callable[[], str] = lambda: "",
                 language: Callable[[], str] = lambda: "fr",
                 mic_factory=audio.Microphone,
                 vad_factory: Callable[[], Callable[[np.ndarray], float]] | None = None,
                 ready: Callable[[], bool] = models.voice_ready,
                 earcons=None,
                 parent: QObject | None = None):
        super().__init__(parent)
        self.transcriber = transcriber
        self.speaker = speaker
        self._microphone_name = microphone_name
        self._language = language
        self._mic_factory = mic_factory
        self._vad_factory = vad_factory or self._silero
        # L'écoute permanente a son propre détecteur : il garde un état entre les blocs.
        self._wake_vad_factory = vad_factory or new_silero
        self._ready = ready
        self._earcons = earcons
        self._lock = threading.Lock()
        self._generation = 0
        self._mic = None
        self._state = VoiceState.IDLE
        self._vad = None
        # La dernière phrase a dû être amplifiée (micro trop faible) : elle ne
        # suffit pas pour confirmer une action (voir app._answer_confirmation_by_voice).
        self.last_was_boosted = False

    # --- État -----------------------------------------------------------------

    @property
    def state(self) -> VoiceState:
        return self._state

    @property
    def is_listening(self) -> bool:
        return self._state in (VoiceState.LISTENING, VoiceState.TRANSCRIBING)

    def available(self) -> bool:
        """Modèles d'écoute installés."""
        return self._ready()

    def _set_state(self, generation: int, state: VoiceState) -> None:
        with self._lock:
            if generation != self._generation:
                return
            self._state = state
        self.state_changed.emit(state)

    def _next_generation(self) -> int:
        with self._lock:
            self._generation += 1
            return self._generation

    def _current(self, generation: int) -> bool:
        return generation == self._generation

    # --- Préparation ----------------------------------------------------------

    def _silero(self):
        if self._vad is None:
            self._vad = new_silero()
        return self._vad

    def warm_up(self) -> None:
        """Charge les modèles en arrière-plan pour que la 1re phrase soit rapide."""
        def work():
            try:
                if self._ready():
                    self._vad_factory()
                    self.transcriber.warm_up()
                self.speaker.warm_up(self._language())
            except Exception:
                log.exception("Préparation de la voix impossible")

        threading.Thread(target=work, name="voice-warmup", daemon=True).start()

    def wake_listener(self, matcher: WakeMatcher) -> WakeListener:
        """L'écoute permanente, avec le même micro et la même transcription."""
        return WakeListener(self.transcriber, matcher, self._microphone_name,
                            self._mic_factory, self._wake_vad_factory, parent=self.parent())

    # --- Écoute ---------------------------------------------------------------

    def listen(self, source: audio.MicSource | None = None) -> bool:
        """Ouvre le micro et attend une phrase. False si c'est impossible.

        source : micro déjà ouvert par l'écoute permanente (« Willow » vient d'être
        dit, la commande est peut-être déjà en train de l'être)."""
        self.stop_speaking()  # Willow se tait quand on lui reparle
        generation = self._next_generation()
        self._close_mic()
        if not self._ready():
            if source is not None:
                source.close()
            self._set_state(generation, VoiceState.IDLE)
            self.failed.emit("voice.not_installed")
            return False

        frames: queue.Queue = source.frames if source is not None else queue.Queue()
        mic = source.mic if source is not None else None
        try:
            vad = self._vad_factory()
            if mic is None:
                mic = self._mic_factory(self._microphone_name(), frames.put)
            with self._lock:
                replaced = not self._current(generation)
                if not replaced:
                    self._mic = mic
            if replaced:
                mic.stop()
                return False
            if source is None:
                mic.start()
        except Exception as exc:
            log.error("Micro impossible à ouvrir (%s)", type(exc).__name__)
            self._close_mic()
            if source is not None:
                source.close()
            self._set_state(generation, VoiceState.IDLE)
            self.failed.emit("voice.mic_error")
            return False

        log.info("Écoute")
        # Son « je t'écoute » : ses blocs ne comptent pas comme de la parole. Micro
        # transmis : l'appel a son propre signal (signal_wake), et la commande est
        # peut-être déjà commencée, donc on garde tout.
        skip = 0
        if source is None and self._play(Earcon.LISTEN):
            skip = int((duration(Earcon.LISTEN) + 0.06) * audio.SAMPLE_RATE / audio.FRAME) + 1
        self._set_state(generation, VoiceState.LISTENING)
        threading.Thread(target=self._listen_worker, args=(generation, vad, frames, skip),
                         name="voice-listen", daemon=True).start()
        return True

    def signal_wake(self) -> None:
        """Son du signal de réveil. Trop court pour passer pour de la parole."""
        if self._earcons:
            self._earcons.play(Earcon.LISTEN, always=True)

    def already_speaking(self, source: audio.MicSource) -> bool:
        """La commande a-t-elle commencé pendant qu'on reconnaissait « Willow » ?"""
        vad = self._vad_factory()
        if hasattr(vad, "reset"):
            vad.reset()
        with source.frames.mutex:
            frames = list(source.frames.queue)
        return sum(vad(frame) >= 0.5 for frame in frames) >= 3  # ~100 ms de parole

    def _play(self, earcon: Earcon) -> bool:
        return bool(self._earcons and self._earcons.play(earcon))

    def _listen_worker(self, generation: int, vad, frames: queue.Queue, skip: int = 0) -> None:
        detector = UtteranceDetector(vad)
        started = time.monotonic()
        phase = Phase.WAITING
        try:
            while self._current(generation):
                try:
                    frame = frames.get(timeout=0.2)
                except queue.Empty:
                    if time.monotonic() - started > 30:  # micro muet ou bloqué
                        phase = Phase.NO_SPEECH
                        break
                    continue
                if skip:
                    skip -= 1
                    continue
                phase = detector.feed(frame)
                self.level.emit(audio.level(frame))
                if phase not in (Phase.WAITING, Phase.SPEAKING):
                    break
        except Exception:
            log.exception("Erreur pendant l'écoute")
            phase = None
        finally:
            self._close_mic(generation)

        if not self._current(generation):
            return
        if phase in (Phase.DONE, Phase.TOO_LONG):
            self._play(Earcon.HEARD)
            self._transcribe(generation, detector.audio())
        else:
            self._play(Earcon.NOTHING)
            self._set_state(generation, VoiceState.IDLE)
            self.failed.emit("voice.no_speech" if phase is Phase.NO_SPEECH else "voice.error")

    def _transcribe(self, generation: int, sound: np.ndarray) -> None:
        self._set_state(generation, VoiceState.TRANSCRIBING)
        log.info("Phrase entendue (%.1f s)", len(sound) / audio.SAMPLE_RATE)
        try:
            louder = audio.boost_quiet(sound)
            self.last_was_boosted = louder is not sound
            text = self.transcriber.transcribe(louder)
        except Exception:
            log.exception("Transcription impossible")
            text, error = "", "voice.error"
        else:
            error = "voice.not_understood"
        del sound  # le son ne vit pas plus longtemps que nécessaire
        if not self._current(generation):
            return
        self._set_state(generation, VoiceState.IDLE)
        if text:
            self.heard.emit(text)
        else:
            self.failed.emit(error)

    def cancel(self) -> None:
        """Arrête l'écoute en cours (on tape au clavier, barre fermée, pause…)."""
        if not self.is_listening:
            return
        generation = self._next_generation()
        self._close_mic()
        log.info("Écoute annulée")
        self._set_state(generation, VoiceState.IDLE)

    def _close_mic(self, generation: int | None = None) -> None:
        with self._lock:
            if generation is not None and not self._current(generation):
                mic = None  # un autre appel s'en est déjà occupé
            else:
                mic, self._mic = self._mic, None
        if mic is not None:
            try:
                mic.stop()
            except Exception:
                log.exception("Fermeture du micro impossible")

    # --- Parole ---------------------------------------------------------------

    def speak(self, text: str) -> None:
        """Dit une réponse (le micro est fermé pendant ce temps)."""
        if not text:
            return
        self.cancel()
        self.speaker.stop()
        generation = self._next_generation()
        language = self._language()
        self._set_state(generation, VoiceState.SPEAKING)

        def work():
            try:
                self.speaker.speak(text, language)
            except Exception:
                log.exception("Réponse parlée impossible")
            self._set_state(generation, VoiceState.IDLE)

        threading.Thread(target=work, name="voice-speak", daemon=True).start()

    def stop_speaking(self) -> None:
        if self._state is VoiceState.SPEAKING:
            generation = self._next_generation()
            self.speaker.stop()
            self._set_state(generation, VoiceState.IDLE)

    def shutdown(self) -> None:
        self._next_generation()
        self._close_mic()
        self.speaker.stop()


def new_silero() -> SileroVad:
    return SileroVad(str(models.file_path(models.SILERO_VAD, "silero_vad.onnx")))


def create_controller(settings, translator) -> VoiceController:
    """Contrôleur réel, branché sur les réglages."""
    from willow.voice.tts import AutoSpeaker

    speaker = AutoSpeaker(lambda: settings.get("voice.fr_voice"),
                          lambda: settings.get("voice.speed"))
    return VoiceController(
        WhisperTranscriber(fallback_language=lambda: translator.language),
        speaker,
        microphone_name=lambda: settings.get("voice.microphone"),
        language=lambda: translator.language,
        earcons=Earcons(lambda: settings.get("voice.sounds")),
    )
