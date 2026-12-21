"""Service des mises à jour (V3) : vérification et installation en arrière-plan.

Un seul par application. Le panneau (Réglages → Aide) l'affiche et le pilote ;
l'application lance la vérification automatique peu après le démarrage.

Rien ne se fait dans la version de développement ni tant que le dépôt GitHub
n'est pas connu (GITHUB_REPO vide).
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

from PySide6.QtCore import QObject, Signal

from willow import GITHUB_REPO, __version__
from willow.core import updates
from willow.core.install import Layout, System, bundle_dir
from willow.core.settings import Settings

log = logging.getLogger("willow.updater")

# États affichés par le panneau.
DEV, NO_REPO, IDLE, CHECKING, UP_TO_DATE, AVAILABLE, DOWNLOADING, INSTALLING, ERROR = (
    "dev", "no_repo", "idle", "checking", "up_to_date", "available", "downloading",
    "installing", "error")
BUSY = (CHECKING, DOWNLOADING, INSTALLING)


class UpdateService(QObject):
    changed = Signal(str)  # nouvel état
    progress = Signal(int, int)  # octets reçus, total
    found = Signal(str)  # version trouvée par la vérification automatique

    _checked = Signal(object, str, bool)  # (UpdateInfo ou None, clé d'erreur, automatique)
    _downloaded = Signal(object, str)  # (dossier de la nouvelle version ou None, clé d'erreur)

    def __init__(self, settings: Settings, repo: str = GITHUB_REPO, current: str = __version__,
                 layout: Layout | None = None, system: System | None = None,
                 bundle=None, check: Callable | None = None, download: Callable | None = None,
                 unpack: Callable | None = None, clock: Callable[[], float] = time.time,
                 parent: QObject | None = None):
        super().__init__(parent)
        self._settings = settings
        self._repo, self.current = repo, current
        self._layout = layout or Layout.default()
        self._system = system or System()
        self._bundle = bundle if bundle is not None else bundle_dir()
        self._check = check or updates.check
        self._download = download or updates.download
        self._unpack = unpack or updates.unpack
        self._clock = clock
        self._cancel = threading.Event()
        self.info: updates.UpdateInfo | None = None
        self.error_key = ""
        self.state = self._initial_state()
        self._checked.connect(self._on_checked)
        self._downloaded.connect(self._on_downloaded)

    def _initial_state(self) -> str:
        if self._bundle is None or not self._layout.contains(self._bundle):
            return DEV  # rien à mettre à jour : pas une version installée
        if not self._repo:
            return NO_REPO
        return IDLE

    @property
    def available_here(self) -> bool:
        return self.state not in (DEV, NO_REPO)

    def _set(self, state: str) -> None:
        self.state = state
        self.changed.emit(state)

    # --- Vérification -------------------------------------------------------------

    def auto_check(self) -> bool:
        """Au démarrage : si c'est permis et pas déjà fait aujourd'hui."""
        if not self.available_here or self.state in BUSY or self.state == AVAILABLE:
            return False
        if not self._settings.get("updates.check"):
            return False
        if self._clock() - self._settings.get("updates.last_check") < updates.CHECK_INTERVAL:
            return False
        return self.check_now(automatic=True)

    def check_now(self, automatic: bool = False) -> bool:
        if not self.available_here or self.state in BUSY:
            return False
        self._set(CHECKING)
        threading.Thread(target=self._check_worker, args=(automatic,), name="update-check",
                         daemon=True).start()
        return True

    def _check_worker(self, automatic: bool) -> None:
        try:
            info = self._check(self._repo, self.current)
        except updates.UpdateError as problem:
            return self._checked.emit(None, str(problem), automatic)
        except Exception:
            log.exception("Vérification des mises à jour")
            return self._checked.emit(None, "updates.error.check", automatic)
        self._checked.emit(info, "", automatic)

    def _on_checked(self, info, error_key: str, automatic: bool) -> None:
        self._settings.set("updates.last_check", int(self._clock()))
        if error_key:
            self.error_key = error_key
            # Une vérification automatique ratée ne dérange personne.
            return self._set(IDLE if automatic else ERROR)
        self.info = info
        if info is None:
            return self._set(UP_TO_DATE)
        self._set(AVAILABLE)
        if automatic:
            self.found.emit(info.version)

    # --- Installation ---------------------------------------------------------------

    def install(self) -> bool:
        """Le clic sur « Installer » est l'accord : téléchargement, vérification, relance."""
        if self.state != AVAILABLE or self.info is None:
            return False
        self._cancel.clear()
        self._set(DOWNLOADING)
        threading.Thread(target=self._install_worker, args=(self.info,), name="update-download",
                         daemon=True).start()
        return True

    def cancel(self) -> None:
        self._cancel.set()

    def _install_worker(self, info: updates.UpdateInfo) -> None:
        try:
            zip_path = self._download(info, updates.downloads_dir(self._layout),
                                      self.progress.emit, self._cancel.is_set)
            target = self._unpack(zip_path, self._layout, info.version)
        except updates.UpdateCancelled:
            return self._downloaded.emit(None, "")
        except updates.UpdateError as problem:
            return self._downloaded.emit(None, str(problem))
        except Exception:
            log.exception("Mise à jour")
            return self._downloaded.emit(None, "updates.error.download")
        self._downloaded.emit(target, "")

    def _on_downloaded(self, target, error_key: str) -> None:
        if target is None:
            self.error_key = error_key
            return self._set(ERROR if error_key else AVAILABLE)
        self._set(INSTALLING)
        args = [str(target / "python" / "pythonw.exe"), "-m", "willow", "--install", "--update"]
        try:
            # La nouvelle version ferme celle-ci, bascule et se lance.
            self._system.launch(args, target)
        except OSError:
            log.exception("Lancement de la mise à jour impossible")
            self.error_key = "updates.error.launch"
            self._set(ERROR)
        else:
            log.info("Mise à jour vers %s lancée", self.info.version if self.info else "?")
