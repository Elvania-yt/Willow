"""Câblage de Willow : instance unique, état, icône, barre, raccourci, boucle Qt."""

import logging
import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from willow import __version__
from willow.core.activation import ActivationServer, notify_running_instance
from willow.core.hotkey import GlobalHotkey, Hotkey, HotkeyError, RegisterResult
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

DEFAULT_HOTKEY = "ctrl+alt+space"


def hotkey_label(hotkey: Hotkey, translator: Translator) -> str:
    return hotkey.display(translator.tr("key.space"), translator.tr("key.shift"))


class WillowApp:
    def __init__(self, argv: list[str]):
        self.argv = argv

    def run(self) -> int:
        self.settings = Settings.load(settings_path())
        name = instance_name()
        guard = SingleInstance(name)

        self.qt_app = QApplication(self.argv)
        self.qt_app.setApplicationName("Willow")
        self.qt_app.setApplicationVersion(__version__)

        if not guard.acquire():
            delivered = notify_running_instance(name)
            log.info("Willow tourne déjà (instance prévenue : %s), fermeture", delivered)
            return 0

        try:
            return self._run_main(name)
        finally:
            guard.release()

    def _run_main(self, name: str) -> int:
        qt_app = self.qt_app
        qt_app.setQuitOnLastWindowClosed(False)  # Willow vit dans l'icône
        qt_app.setWindowIcon(app_icon())
        setTheme(Theme.AUTO)  # suit le thème clair/sombre de Windows

        self.translator = Translator(
            resolve_language(self.settings.get("general.language")),
            self.settings.get("personality.tone"),
        )
        self.state = StateController()
        self.state.changed.connect(lambda s: log.info("État : %s", s.value))

        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.error("Zone de notification indisponible")

        self.bar = CommandBar(self.translator)
        # Le cerveau arrive à l'étape 6.
        self.bar.submitted.connect(
            lambda _text: self.bar.show_answer(self.translator.tr("bar.not_ready"))
        )

        self.tray = TrayIcon(self.translator, self.state)
        # Le panneau de réglages arrive à l'étape 5.
        self.tray.settings_action.setEnabled(False)
        self.tray.open_bar_requested.connect(self.bar.open)
        self.tray.quit_requested.connect(qt_app.quit)
        self.tray.show()

        self.hotkey = GlobalHotkey()
        self.hotkey.pressed.connect(self._on_hotkey)
        self.apply_hotkey_setting()

        # Relancer Willow alors qu'il tourne déjà ouvre la barre de texte.
        server = ActivationServer(name)
        server.activated.connect(self.bar.open)

        self._allow_ctrl_c()
        log.info("Willow %s prêt", __version__)
        code = qt_app.exec()

        self.hotkey.close()
        server.close()
        self.tray.hide()
        log.info("Willow éteint")
        return code

    # --- Raccourci ------------------------------------------------------------

    def apply_hotkey_setting(self) -> None:
        """Enregistre le raccourci des réglages et prévient en cas de souci."""
        text = self.settings.get("general.hotkey")
        try:
            hotkey = Hotkey.parse(text)
        except HotkeyError:
            log.warning("Raccourci invalide dans les réglages : %r", text)
            hotkey = Hotkey.parse(DEFAULT_HOTKEY)
            self.tray.show_message(self.translator.tr("hotkey.invalid", combo=text))

        label = hotkey_label(hotkey, self.translator)
        result = self.hotkey.register(hotkey)
        if result is RegisterResult.CONFLICT:
            self.tray.show_message(self.translator.tr("hotkey.conflict", combo=label))
        elif result is RegisterResult.FAILED:
            self.tray.show_message(self.translator.tr("hotkey.failed", combo=label))
        elif hotkey.is_known_windows_shortcut:
            self.tray.show_message(self.translator.tr("hotkey.windows_shortcut", combo=label))

    def _on_hotkey(self) -> None:
        # Le raccourci réactive Willow s'il était en pause (cahier des charges).
        if self.state.is_paused:
            self.state.resume()
            self.bar.open()
        else:
            self.bar.toggle()

    # --- Divers ---------------------------------------------------------------

    def _allow_ctrl_c(self) -> None:
        """Ctrl+C dans la console ferme Willow proprement (utile en développement)."""
        if sys.stderr is None:
            return
        signal.signal(signal.SIGINT, lambda *_: self.qt_app.quit())
        # Qt bloque Python dans sa boucle : un minuteur lui rend la main pour voir le signal.
        timer = QTimer(self.qt_app)
        timer.timeout.connect(lambda: None)
        timer.start(250)
