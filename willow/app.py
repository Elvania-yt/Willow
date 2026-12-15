"""Câblage de Willow : instance unique, état, icône, boucle Qt."""

import logging
import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from willow import __version__
from willow.core.activation import ActivationServer, notify_running_instance
from willow.core.i18n import Translator, resolve_language
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.core.single_instance import SingleInstance, instance_name
from willow.core.state import StateController
from willow.ui.command_bar import CommandBar
from willow.ui.fluent import Theme, setTheme
from willow.ui.icons import app_icon
from willow.ui.tray import TrayIcon

log = logging.getLogger("willow.app")


class WillowApp:
    def __init__(self, argv: list[str]):
        self.argv = argv

    def run(self) -> int:
        settings = Settings.load(settings_path())
        name = instance_name()
        guard = SingleInstance(name)

        qt_app = QApplication(self.argv)
        qt_app.setApplicationName("Willow")
        qt_app.setApplicationVersion(__version__)

        if not guard.acquire():
            delivered = notify_running_instance(name)
            log.info("Willow tourne déjà (instance prévenue : %s), fermeture", delivered)
            return 0

        try:
            return self._run_main(qt_app, settings, name)
        finally:
            guard.release()

    def _run_main(self, qt_app: QApplication, settings: Settings, name: str) -> int:
        qt_app.setQuitOnLastWindowClosed(False)  # Willow vit dans l'icône
        qt_app.setWindowIcon(app_icon())
        setTheme(Theme.AUTO)  # suit le thème clair/sombre de Windows

        translator = Translator(
            resolve_language(settings.get("general.language")),
            settings.get("personality.tone"),
        )
        state = StateController()
        state.changed.connect(lambda s: log.info("État : %s", s.value))

        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.error("Zone de notification indisponible")

        bar = CommandBar(translator)
        # Le cerveau arrive à l'étape 6.
        bar.submitted.connect(lambda _text: bar.show_answer(translator.tr("bar.not_ready")))

        tray = TrayIcon(translator, state)
        # Le panneau de réglages arrive à l'étape 5.
        tray.settings_action.setEnabled(False)
        tray.open_bar_requested.connect(bar.open)
        tray.quit_requested.connect(qt_app.quit)
        tray.show()

        # Relancer Willow alors qu'il tourne déjà ouvre la barre de texte.
        server = ActivationServer(name)
        server.activated.connect(bar.open)

        self._allow_ctrl_c(qt_app)
        log.info("Willow %s prêt", __version__)
        code = qt_app.exec()

        server.close()
        tray.hide()
        log.info("Willow éteint")
        return code

    @staticmethod
    def _allow_ctrl_c(qt_app: QApplication) -> None:
        """Ctrl+C dans la console ferme Willow proprement (utile en développement)."""
        if sys.stderr is None:
            return
        signal.signal(signal.SIGINT, lambda *_: qt_app.quit())
        # Qt bloque Python dans sa boucle : un minuteur lui rend la main pour voir le signal.
        timer = QTimer(qt_app)
        timer.timeout.connect(lambda: None)
        timer.start(250)
