"""Service du compte (V4) : connexion et synchronisation en arrière-plan.

Un seul par application. Tous les appels réseau passent un par un par un même
thread ; les réglages, eux, ne changent que dans le thread de l'interface.

Quand on est connecté, la synchronisation part peu après le démarrage, à la
connexion, quelques secondes après un changement, puis de temps en temps. Sans
Internet, elle réessaie plus tard sans déranger. Sans compte, aucun envoi.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from willow import SUPABASE_KEY, SUPABASE_URL
from willow.core import sync
from willow.core.cloud import CloudClient, CloudError, Offline, SessionStore, SignedOut
from willow.core.paths import data_dir
from willow.core.settings import Settings

log = logging.getLogger("willow.account")

# États du compte.
OFF, SIGNED_OUT, SENDING, CODE_SENT, CHECKING, SIGNED_IN, LEAVING = (
    "off", "signed_out", "sending", "code_sent", "checking", "signed_in", "leaving")

START_DELAY_MS = 10_000
CHANGE_DELAY_MS = 5_000  # plusieurs changements de suite : un seul envoi
BUSY_DELAY_MS = 30_000  # une fenêtre est ouverte : on n'y change rien sous ses yeux
PERIOD_MS = 30 * 60_000
RETRY_MS = (60_000, 5 * 60_000, PERIOD_MS)
MAX_ROUNDS = 3  # un autre PC écrit en même temps : on recommence, sans s'acharner


class AccountService(QObject):
    changed = Signal()  # état, erreur ou synchronisation : la page se met à jour
    applied = Signal()  # des réglages sont arrivés du compte
    ended = Signal()  # session terminée par le serveur : il faut se reconnecter

    _finished = Signal(object, object, object)  # (suite, résultat, erreur)
    _edited = Signal()

    def __init__(self, settings: Settings, client: CloudClient | None = None,
                 state: sync.SyncState | None = None, can_apply: Callable[[], bool] = lambda: True,
                 clock: Callable[[], float] = time.time, parent: QObject | None = None):
        super().__init__(parent)
        self._settings, self._can_apply, self._clock = settings, can_apply, clock
        if client is None and SUPABASE_URL and SUPABASE_KEY:
            client = CloudClient(SUPABASE_URL, SUPABASE_KEY, SessionStore(data_dir() / "session.bin"))
        self._client = client
        self._memory = state or sync.SyncState(data_dir() / "sync.json")
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._stopped = False
        self._failures = 0
        self.syncing = False
        self.error_key = ""
        self.email = ""
        self.state = OFF
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.sync_now)
        self._finished.connect(self._on_finished)
        self._edited.connect(self._on_edited)
        if client is None:
            return
        self.state = SIGNED_OUT
        settings.subscribe(self._on_setting_changed)
        if client.session is not None:
            self.state, self.email = SIGNED_IN, client.session.email
            self._memory.use_account(client.session.user_id)
            self._timer.start(START_DELAY_MS)

    @property
    def last_sync(self) -> float:
        return self._memory.last_sync

    def stop(self) -> None:
        """À la fermeture de Willow. Un envoi pas encore fait partira au prochain démarrage."""
        self._stopped = True
        self._timer.stop()
        self._jobs.put(None)

    # --- Thread du réseau -----------------------------------------------------------

    def _run(self, job: Callable, then: Callable) -> None:
        if self._stopped:
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._work, name="account", daemon=True)
            self._thread.start()
        self._jobs.put((job, then))

    def _work(self) -> None:
        while (item := self._jobs.get()) is not None:
            job, then = item
            result, error = None, None
            try:
                result = job()
            except CloudError as problem:
                error = problem
            except Exception:
                log.exception("Compte en ligne")
                error = CloudError("account.error.unexpected")
            if self._stopped:
                return
            try:
                self._finished.emit(then, result, error)
            except RuntimeError:  # objet Qt détruit : Willow se ferme
                return

    def _on_finished(self, then: Callable, result, error) -> None:
        if self._stopped:
            return
        try:
            then(result, error)
        except Exception:
            log.exception("Compte en ligne")
            self._sync_failed(CloudError("account.error.unexpected"))

    def _set(self, state: str, error_key: str = "") -> None:
        self.state, self.error_key = state, error_key
        self.changed.emit()

    # --- Connexion --------------------------------------------------------------------

    def request_code(self, email: str) -> bool:
        if self.state not in (SIGNED_OUT, CODE_SENT):
            return False
        email = email.strip()

        def then(_result, error) -> None:
            if error:
                return self._set(SIGNED_OUT, str(error))
            self.email = email
            self._set(CODE_SENT)

        self._set(SENDING)
        self._run(lambda: self._client.request_code(email), then)
        return True

    def cancel_code(self) -> None:
        """« Changer d'adresse »."""
        if self.state == CODE_SENT:
            self.email = ""
            self._set(SIGNED_OUT)

    def verify_code(self, code: str) -> bool:
        if self.state != CODE_SENT:
            return False
        email = self.email

        def then(session, error) -> None:
            if error:
                return self._set(CODE_SENT, str(error))
            log.info("Compte connecté")
            self._memory.use_account(session.user_id)
            self.email = session.email
            self._failures = 0
            self._set(SIGNED_IN)
            self.sync_now()

        self._set(CHECKING)
        self._run(lambda: self._client.verify_code(email, code), then)
        return True

    def sign_out(self) -> bool:
        """Les réglages restent sur ce PC et en ligne."""
        return self._leave(self._client.sign_out if self._client else None)

    def delete_account(self) -> bool:
        """Efface le compte en ligne. Les réglages restent sur ce PC."""
        return self._leave(self._client.delete_account if self._client else None)

    def _leave(self, job: Callable | None) -> bool:
        if self.state != SIGNED_IN or job is None:
            return False

        def then(_result, error) -> None:
            if error and not isinstance(error, SignedOut):
                self._set(SIGNED_IN, str(error))
                self._timer.start(PERIOD_MS)
                return
            log.info("Compte déconnecté")
            self._forget(str(error) if error else "")

        self._timer.stop()
        self.syncing = False
        self._set(LEAVING)
        self._run(job, then)
        return True

    def _forget(self, error_key: str = "") -> None:
        self._timer.stop()
        self._memory.clear()
        self.syncing = False
        self.email = ""
        self._set(SIGNED_OUT, error_key)

    # --- Synchronisation ----------------------------------------------------------------

    def _on_setting_changed(self, key: str, value) -> None:
        """Peut venir du thread des commandes (« quand je dis X, fais Y »)."""
        if self.state == SIGNED_IN and self._memory.note_change(key, value):
            self._edited.emit()

    def _on_edited(self) -> None:
        if self.state == SIGNED_IN and not self._stopped:
            self._timer.start(CHANGE_DELAY_MS)

    def sync_now(self) -> bool:
        if self.state != SIGNED_IN or self.syncing or self._stopped:
            return False
        self._timer.stop()
        self.syncing = True
        self.changed.emit()
        self._fetch(1)
        return True

    def _fetch(self, round_: int) -> None:
        self._run(self._client.fetch_settings,
                  lambda rows, error: self._on_fetched(rows, error, round_))

    def _on_fetched(self, rows, error, round_: int) -> None:
        if self.state != SIGNED_IN:
            return
        if error:
            return self._sync_failed(error)
        if not self._can_apply():
            self.syncing = False
            self._timer.start(BUSY_DELAY_MS)
            return self.changed.emit()
        plan = sync.make_plan(self._settings, self._memory, rows, self._client.clock_offset)
        for key, value in plan.apply.items():
            self._settings.set(key, value)
        # Après les réglages : une coupure entre les deux ne fait jamais passer une
        # ancienne valeur pour un changement fait ici.
        self._memory.save()
        if plan.apply:
            log.info("Réglages reçus du compte : %d", len(plan.apply))
            self.applied.emit()
        if not plan.push:
            return self._synced()
        self._run(lambda: self._client.push_settings(plan.push),
                  lambda taken, problem: self._on_pushed(plan.push, taken, problem, round_))

    def _on_pushed(self, sent: list[dict], taken, error, round_: int) -> None:
        if self.state != SIGNED_IN:
            return
        if error:
            return self._sync_failed(error)
        complete = sync.accept(self._settings, self._memory, sent, taken)
        log.info("Réglages envoyés au compte : %d", len(taken))
        if complete:
            return self._synced()
        self._memory.save()
        if round_ < MAX_ROUNDS:
            return self._fetch(round_ + 1)
        self._sync_failed(Offline())

    def _synced(self) -> None:
        self._memory.last_sync = self._clock()
        self._memory.save()
        self.syncing = False
        self._failures = 0
        self.error_key = ""
        # Un changement fait pendant l'envoi a déjà relancé le minuteur : le garder.
        if not self._timer.isActive():
            self._timer.start(PERIOD_MS)
        self.changed.emit()

    def _sync_failed(self, error: CloudError) -> None:
        self.syncing = False
        if self.state != SIGNED_IN:
            return
        if isinstance(error, SignedOut):
            self._forget(str(error))
            return self.ended.emit()
        self.error_key = str(error)
        self._timer.start(RETRY_MS[min(self._failures, len(RETRY_MS) - 1)])
        self._failures += 1
        self.changed.emit()
