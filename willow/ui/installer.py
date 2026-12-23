"""Fenêtres d'installation et de désinstallation (V3).

    pythonw.exe -m willow --install [--no-launch]   depuis un paquet décompressé
    pythonw.exe -m willow --uninstall               depuis « Applications installées »

Un Willow déjà ouvert est d'abord prié de se fermer (canal local, message
« quit »). S'il ne répond pas (ancienne version), on demande de le quitter.
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
from typing import Callable

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout

from willow.core import autostart
from willow.core.activation import QUIT, notify_running_instance
from willow.core.i18n import Translator
from willow.core.install import (
    InstallError,
    Layout,
    System,
    install,
    launch_args,
    read_manifest,
    roll_back,
    started_fine,
    uninstall,
)
from willow.core.paths import data_dir
from willow.core.single_instance import SingleInstance, instance_name
from willow.ui.fluent import (
    BodyLabel,
    CheckBox,
    IndeterminateProgressBar,
    PrimaryPushButton,
    PushButton,
    SubtitleLabel,
)
from willow.ui.icons import app_icon, ico_bytes

log = logging.getLogger("willow.installer")

CLOSE_TIMEOUT = 10.0  # secondes pour qu'un Willow ouvert se ferme
HEALTH_WAIT = 8.0  # secondes : une nouvelle version qui plante avant revient à l'ancienne
AUTO_CLOSE_MS = 3000  # fenêtre de mise à jour : se ferme seule quand tout va bien


def willow_is_running() -> bool:
    guard = SingleInstance(instance_name())
    if guard.acquire():
        guard.release()
        return False
    return True


def close_running_willow(timeout: float = CLOSE_TIMEOUT, sleep=time.sleep) -> bool:
    """Demande au Willow ouvert de se fermer. True quand plus aucun ne tourne."""
    if not willow_is_running():
        return True
    notify_running_instance(instance_name(), message=QUIT)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        sleep(0.2)
        if not willow_is_running():
            return True
    return False


class _Window(QDialog):
    """Petite fenêtre commune : titre, texte, barre d'attente, boutons."""

    def __init__(self, translator: Translator, title_key: str, parent=None):
        super().__init__(parent)
        self._tr = translator
        self.setWindowTitle(translator.tr(title_key))
        self.setWindowIcon(app_icon())
        self.setMinimumWidth(460)
        self.title = SubtitleLabel(translator.tr(title_key), self)
        self.text = BodyLabel(self)
        self.text.setWordWrap(True)
        self.progress = IndeterminateProgressBar(self)
        self.progress.hide()
        self.buttons = QHBoxLayout()
        self.buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(self.title)
        layout.addWidget(self.text)
        self.extra = QVBoxLayout()
        layout.addLayout(self.extra)
        layout.addWidget(self.progress)
        layout.addLayout(self.buttons)

    def _button(self, key: str, slot, primary: bool = False):
        button = (PrimaryPushButton if primary else PushButton)(self._tr.tr(key), self)
        button.clicked.connect(slot)
        self.buttons.addWidget(button)
        return button

    def set_busy(self, text: str) -> None:
        self.text.setText(text)
        self.progress.show()
        self.progress.start()

    def set_idle(self, text: str) -> None:
        self.text.setText(text)
        self.progress.stop()
        self.progress.hide()


class InstallWindow(_Window):
    """Installe le paquet d'où vient ce programme, puis lance Willow installé."""

    _finished = Signal(str, str, str)  # (version en service, clé d'erreur, version précédente)

    def __init__(self, translator: Translator, bundle, layout: Layout, system: System,
                 launch: bool = True, close_running: Callable[[], bool] = close_running_willow,
                 update: bool = False, health_wait: float = HEALTH_WAIT, parent=None):
        super().__init__(translator, "updates.title" if update else "install.title", parent)
        self._bundle, self._layout, self._system = bundle, layout, system
        self._launch, self._close_running = launch, close_running
        self._update, self._health_wait = update, health_wait
        self.version = ""
        self.error = ""
        # Raccourci sur le bureau : seulement si on le demande (jamais à une mise à jour).
        self.desktop_box = CheckBox(translator.tr("install.desktop_shortcut"), self)
        self.desktop_box.setChecked(False)
        self.desktop_box.setVisible(not update)
        self.extra.addWidget(self.desktop_box)
        # Une installation attend le clic (pour laisser cocher la case) ; une mise à jour
        # démarre seule (run appelle start).
        self.install_button = self._button("install.button", self.start, primary=True)
        self.install_button.setVisible(not update)
        if not update:
            self.text.setText(translator.tr("install.ready"))
        self.retry_button = self._button("install.retry", self.start)
        self.close_button = self._button("install.close", self.accept, primary=True)
        self.retry_button.hide()
        self.close_button.hide()
        self._finished.connect(self._on_finished)

    def start(self, *_args) -> None:
        self.install_button.hide()
        self.retry_button.hide()
        self.close_button.hide()
        if self._bundle is None:
            return self._fail("install.error.not_bundle")
        try:
            version = read_manifest(self._bundle)["version"]
        except InstallError as problem:
            return self._fail(str(problem))
        self.set_busy(self._tr.tr("install.closing"))
        if not self._close_running():
            self.set_idle(self._tr.tr("install.close_first"))
            self.retry_button.show()
            return
        key = "updates.installing" if self._update else "install.copying"
        self.set_busy(self._tr.tr(key, version=version))
        icon = ico_bytes()  # dans le fil de l'interface (dessin Qt)
        description = self._tr.tr("install.shortcut_desc")
        previous = self._layout.current.resolve() if self._layout.is_installed() else None
        desktop = self.desktop_box.isChecked() and not self._update
        self.desktop_box.setEnabled(False)
        threading.Thread(target=self._work, args=(icon, description, previous, desktop),
                         daemon=True).start()

    def _work(self, icon: bytes, description: str, previous, desktop: bool = False) -> None:
        try:
            target = install(self._bundle, self._layout, self._system, icon, description,
                             desktop_shortcut=desktop)
            version = read_manifest(target)["version"]
        except InstallError as problem:
            return self._finished.emit("", str(problem), "")
        except Exception:
            log.exception("Installation impossible")
            return self._finished.emit("", "install.error.copy", "")
        if not self._launch:
            return self._finished.emit(version, "", "")
        process = self._system.launch(launch_args(self._layout.pythonw), self._layout.current)
        if (self._update and previous is not None and previous != target.resolve()
                and not started_fine(process, self._health_wait)):
            old = roll_back(previous, self._layout, self._system, description)
            self._system.launch(launch_args(self._layout.pythonw), self._layout.current)
            return self._finished.emit(old, "updates.rolled_back", version)
        self._finished.emit(version, "", "")

    def _on_finished(self, version: str, error_key: str, other: str) -> None:
        if error_key == "updates.rolled_back":
            self.version, self.error = version, error_key
            self.set_idle(self._tr.tr(error_key, version=other, previous=version))
            self.close_button.show()
            return
        self.desktop_box.setEnabled(True)
        if error_key:
            return self._fail(error_key)
        self.desktop_box.hide()
        self.version = version
        key = "updates.done" if self._update else "install.done"
        self.set_idle(self._tr.tr(key, version=version))
        self.close_button.show()
        if self._update:
            QTimer.singleShot(AUTO_CLOSE_MS, self.accept)

    def _fail(self, key: str) -> None:
        self.error = key
        self.set_idle(self._tr.tr(key))
        self.retry_button.setVisible(key != "install.error.not_bundle")
        self.close_button.show()


class UninstallWindow(_Window):
    def __init__(self, translator: Translator, layout: Layout, system: System,
                 close_running: Callable[[], bool] = close_running_willow,
                 remove_autostart: Callable[[], None] | None = None,
                 parent=None):
        super().__init__(translator, "uninstall.title", parent)
        self._layout, self._system, self._close_running = layout, system, close_running
        self._remove_autostart = remove_autostart or autostart.remove
        self.uninstalled = False
        self.text.setText(translator.tr("uninstall.confirm"))
        self.delete_data = CheckBox(translator.tr("uninstall.delete_data"), self)
        self.delete_data.stateChanged.connect(self._on_delete_data_changed)
        self.extra.addWidget(self.delete_data)
        self._data_warned = False  # effacer les données demande un second clic
        self.cancel_button = self._button("panel.cancel", self.reject)
        self.uninstall_button = self._button("uninstall.button", self.run, primary=True)
        self.close_button = self._button("install.close", self.accept, primary=True)
        self.close_button.hide()

    def _on_delete_data_changed(self, *_args) -> None:
        if self.uninstalled:
            return
        self._data_warned = False
        self.text.setText(self._tr.tr("uninstall.confirm"))
        self.uninstall_button.setText(self._tr.tr("uninstall.button"))

    def run(self, *_args) -> None:
        if self.uninstalled:
            return
        if self.delete_data.isChecked() and not self._data_warned:
            self._data_warned = True
            self.text.setText(self._tr.tr("uninstall.delete_data_warning"))
            self.uninstall_button.setText(self._tr.tr("uninstall.button_delete"))
            return
        if not self._close_running():
            self.text.setText(self._tr.tr("install.close_first"))
            return
        uninstall(self._layout, self._system, self._remove_autostart, delete_folder=False)
        if self.delete_data.isChecked():
            delete_user_data()
        self.uninstalled = True
        self.delete_data.hide()
        self.cancel_button.hide()
        self.uninstall_button.hide()
        self.close_button.show()
        self.text.setText(self._tr.tr("uninstall.done"))

    def clean_up(self) -> None:
        """À la fermeture de la fenêtre : efface le dossier d'installation quand ce
        programme sera terminé (avant, ses propres fichiers sont encore ouverts)."""
        if self.uninstalled:
            self._system.delete_later(self._layout.root)


def delete_user_data() -> None:
    """Réglages, historique, rappels, modèles et journaux (%APPDATA%\\Willow)."""
    folder = data_dir()
    log.info("Données de Willow supprimées à la désinstallation")
    logging.shutdown()  # le journal est dans ce dossier
    for handler in logging.getLogger().handlers[:]:
        logging.getLogger().removeHandler(handler)
    shutil.rmtree(folder, ignore_errors=True)


def run(argv: list[str]) -> int:
    """Point d'entrée de --install et --uninstall."""
    from PySide6.QtWidgets import QApplication

    from willow.core.i18n import resolve_language
    from willow.core.install import bundle_dir
    from willow.core.paths import settings_path
    from willow.core.settings import Settings
    from willow.ui.fluent import Theme, setTheme

    app = QApplication(argv)
    app.setWindowIcon(app_icon())
    setTheme(Theme.AUTO)
    language = resolve_language(Settings.load(settings_path()).get("general.language"))
    translator = Translator(language)
    layout, system = Layout.default(), System()
    if "--uninstall" in argv:
        window = UninstallWindow(translator, layout, system)
        window.show()
        try:
            window.exec()
        finally:
            window.clean_up()  # même si la fenêtre a planté : Willow est déjà retiré
        return 0
    update = "--update" in argv
    window = InstallWindow(translator, bundle_dir(), layout, system,
                           launch="--no-launch" not in argv, update=update)
    window.show()
    if update:
        window.start()
    window.exec()
    return 0 if not getattr(window, "error", "") else 1
