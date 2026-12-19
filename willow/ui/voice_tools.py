"""Outils de la voix partagés par l'assistant du premier lancement et le panneau.

- ModelDownloader : télécharge les modèles dans un thread. Un seul par
  application : un téléchargement lancé dans l'assistant continue (et se voit)
  dans le panneau.
- MicLevelTest : ouvre le micro pour afficher son niveau, sans rien garder.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from willow.voice import audio, models

log = logging.getLogger("willow.voice_tools")

MIC_TEST_MS = 15_000


class ModelDownloader(QObject):
    progress = Signal(int, int)  # octets reçus, total
    finished = Signal(str)  # "" = réussi, sinon "failed" ou "cancelled"

    def __init__(self, download: Callable | None = None, parent: QObject | None = None):
        super().__init__(parent)
        # Résolu à l'appel : les tests peuvent remplacer models.download.
        self._download = download or (lambda **kw: models.download(**kw))
        self._cancel = threading.Event()
        self.running = False
        self.last_progress: tuple[int, int] | None = None
        self.progress.connect(lambda done, total: setattr(self, "last_progress", (done, total)))
        self.finished.connect(self._on_finished)

    def start(self) -> bool:
        """Le clic sur « Télécharger » est le consentement : rien ne part sans lui."""
        if self.running:
            return False
        self.running = True
        self.last_progress = None
        self._cancel.clear()
        log.info("Téléchargement des modèles de la voix demandé")
        threading.Thread(target=self._worker, name="voice-download", daemon=True).start()
        return True

    def cancel(self) -> None:
        self._cancel.set()

    def _worker(self) -> None:
        try:
            self._download(progress=self.progress.emit, cancelled=self._cancel.is_set)
        except models.DownloadCancelled:
            result = "cancelled"
        except Exception as exc:
            log.error("Téléchargement des modèles échoué (%s)", exc)
            result = "failed"
        else:
            result = ""
        self.finished.emit(result)

    def _on_finished(self, _result: str) -> None:
        self.running = False


class MicLevelTest(QObject):
    """Niveau du micro en direct, arrêté tout seul au bout de 15 s."""

    level = Signal(float)
    stopped = Signal()

    def __init__(self, mic_factory=None, parent: QObject | None = None):
        super().__init__(parent)
        self._mic_factory = mic_factory or (lambda *a: audio.Microphone(*a))
        self._mic = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.stop)

    @property
    def running(self) -> bool:
        return self._mic is not None

    def start(self, microphone_name: str) -> bool:
        self.stop()
        mic = self._mic_factory(microphone_name,
                                lambda frame: self.level.emit(audio.level(frame)))
        try:
            mic.start()
        except Exception as exc:
            log.error("Test du micro impossible (%s)", type(exc).__name__)
            return False
        self._mic = mic
        self._timer.start(MIC_TEST_MS)
        return True

    def stop(self) -> None:
        mic, self._mic = self._mic, None
        self._timer.stop()
        if mic is None:
            return
        try:
            mic.stop()
        except Exception:
            log.exception("Arrêt du test du micro impossible")
        self.stopped.emit()
