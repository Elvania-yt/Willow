"""Exécute les commandes hors du thread de l'interface.

Une commande peut être lente (index des applis, recherche de fichiers…) :
elle tourne dans un thread à part pour que l'interface ne gèle jamais. Un seul
thread : les commandes passent l'une après l'autre, dans l'ordre.
"""

from __future__ import annotations

import logging
from typing import Callable

from PySide6.QtCore import QObject, QThreadPool, Signal

from willow.core.dispatcher import Dispatcher
from willow.plugins.base import Response, error

log = logging.getLogger("willow.runner")


class CommandRunner(QObject):
    finished = Signal(object)  # Response, reçue dans le thread de l'interface

    def __init__(self, dispatcher: Dispatcher, parent: QObject | None = None):
        super().__init__(parent)
        self.dispatcher = dispatcher
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)

    def submit(self, text: str) -> None:
        # Une seule commande à la fois : sans cela, « laisse tomber » attendrait la fin
        # de l'attente qu'il doit arrêter.
        if self.dispatcher.is_cancel(text):
            self.dispatcher.interrupt()
        self._start(lambda: self.dispatcher.handle(text))

    def run_action(self, action: Callable[[], Response], label: str) -> None:
        self._start(lambda: self.dispatcher.safe_call(action, label))

    def answer_confirmation(self, yes: bool) -> None:
        self._start(lambda: self.dispatcher.answer_confirmation(yes))

    def answer_choice(self, index: int) -> None:
        self._start(lambda: self.dispatcher.answer_choice(index))

    def clear_pending(self) -> None:
        """Abandonne la question en cours (barre fermée). Sans réponse à afficher."""
        self._pool.start(self.dispatcher.clear_pending)

    def start_plugins(self) -> None:
        """Lance la préparation de chaque plugin (index…) en arrière-plan."""
        for plugin in self.dispatcher.ctx.plugins:
            QThreadPool.globalInstance().start(lambda p=plugin: self._start_plugin(p))

    def _start_plugin(self, plugin) -> None:
        try:
            plugin.start(self.dispatcher.ctx)
        except Exception:
            log.exception("Préparation du plugin %s impossible", plugin.id)

    def _start(self, job: Callable[[], Response]) -> None:
        def task() -> None:
            try:
                response = job()
            except Exception:  # filet de sécurité : le répartiteur attrape déjà tout
                log.exception("Erreur inattendue pendant une commande")
                response = error(self.dispatcher.ctx.tr("error.plugin"))
            self.finished.emit(response)

        self._pool.start(task)

    def wait(self, timeout_ms: int = 5000) -> bool:
        return self._pool.waitForDone(timeout_ms)
