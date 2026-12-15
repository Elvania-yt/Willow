"""Icône de Willow dans la zone de notification.

- Clic gauche : met en pause ou réactive Willow (cahier des charges).
- Clic droit : menu (barre de texte, réglages, pause, quitter).
"""

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QSystemTrayIcon

from willow.core.i18n import Translator
from willow.core.state import StateController, WillowState
from willow.ui.fluent import Action, SystemTrayMenu
from willow.ui.icons import app_icon


class TrayIcon(QObject):
    open_bar_requested = Signal()
    settings_requested = Signal()
    quit_requested = Signal()

    def __init__(self, translator: Translator, state: StateController, parent=None):
        super().__init__(parent)
        self._tr = translator
        self._state = state
        self._icons = {False: app_icon(paused=False), True: app_icon(paused=True)}

        self.icon = QSystemTrayIcon(self)
        self.menu = SystemTrayMenu()

        # « triggered » transmet un booléen (case cochée) : on l'ignore.
        self.open_bar_action = Action(triggered=lambda *_: self.open_bar_requested.emit())
        self.settings_action = Action(triggered=lambda *_: self.settings_requested.emit())
        self.pause_action = Action(triggered=lambda *_: state.toggle())
        self.quit_action = Action(triggered=lambda *_: self.quit_requested.emit())

        self.menu.addAction(self.open_bar_action)
        self.menu.addAction(self.settings_action)
        self.menu.addAction(self.pause_action)
        self.menu.addSeparator()
        self.menu.addAction(self.quit_action)
        self.icon.setContextMenu(self.menu)

        self.icon.activated.connect(self._on_activated)
        state.changed.connect(self._refresh)
        self.retranslate()

    def show(self) -> None:
        self.icon.show()

    def hide(self) -> None:
        self.icon.hide()

    def show_message(self, text: str) -> None:
        """Bulle Windows : réservée aux erreurs et réponses (Willow est discret)."""
        self.icon.showMessage(self._tr.tr("app.name"), text, self._icons[False])

    def retranslate(self) -> None:
        self.open_bar_action.setText(self._tr.tr("tray.open_bar"))
        self.settings_action.setText(self._tr.tr("tray.settings"))
        self.quit_action.setText(self._tr.tr("tray.quit"))
        self._refresh(self._state.state)

    def _refresh(self, state: WillowState) -> None:
        paused = state is WillowState.PAUSED
        self.icon.setIcon(self._icons[paused])
        self.icon.setToolTip(
            self._tr.tr("tray.tooltip.paused" if paused else "tray.tooltip.active")
        )
        self.pause_action.setText(self._tr.tr("tray.resume" if paused else "tray.pause"))

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._state.toggle()
