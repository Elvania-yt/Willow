"""Fenêtre de choix du raccourci : on appuie sur la combinaison voulue.

Avant d'accepter, on vérifie que la combinaison est valide, qu'aucune autre
appli ne l'utilise, et on prévient si c'est un raccourci connu de Windows.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout

from willow.core.hotkey import Hotkey, HotkeyError, RegisterResult, check_available
from willow.core.i18n import Translator
from willow.ui.fluent import BodyLabel, CaptionLabel, LineEdit, PrimaryPushButton, PushButton

_QT_MODIFIERS = (
    (Qt.KeyboardModifier.ControlModifier, "ctrl"),
    (Qt.KeyboardModifier.AltModifier, "alt"),
    (Qt.KeyboardModifier.ShiftModifier, "shift"),
    (Qt.KeyboardModifier.MetaModifier, "win"),
)


def qt_key_name(key: int) -> str | None:
    """Nom d'une touche Qt dans le format de Willow, ou None si non prise en charge."""
    if Qt.Key.Key_A.value <= key <= Qt.Key.Key_Z.value:
        return chr(key).lower()
    if Qt.Key.Key_0.value <= key <= Qt.Key.Key_9.value:
        return chr(key)
    if Qt.Key.Key_F1.value <= key <= Qt.Key.Key_F24.value:
        return f"f{key - Qt.Key.Key_F1.value + 1}"
    if key == Qt.Key.Key_Space.value:
        return "space"
    return None


def qt_to_hotkey_text(key: int, modifiers) -> str | None:
    """Combinaison Qt → texte « ctrl+alt+space », ou None si incomplète."""
    name = qt_key_name(key)
    if name is None:
        return None
    mods = [label for flag, label in _QT_MODIFIERS if modifiers & flag]
    return "+".join([*mods, name])


class KeyCaptureEdit(LineEdit):
    """Champ qui affiche la combinaison pressée au lieu de taper du texte."""

    captured = Signal(str)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            event.ignore()  # Échap ferme la fenêtre, Tab change de bouton
            return
        text = qt_to_hotkey_text(event.key(), event.modifiers())
        if text is not None:
            self.captured.emit(text)
        event.accept()

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        event.accept()


class HotkeyDialog(QDialog):
    def __init__(self, translator: Translator, current: Hotkey | None, parent=None):
        super().__init__(parent)
        self._tr = translator
        self._current = current
        self.result_text: str | None = None

        self.setWindowTitle(translator.tr("panel.hotkey.title"))
        self.setMinimumWidth(420)

        self.capture = KeyCaptureEdit(self)
        self.capture.setReadOnly(True)
        self.capture.setPlaceholderText(translator.tr("panel.hotkey.press"))
        self.capture.captured.connect(self.try_combination)

        self.message = CaptionLabel(self)
        self.message.setWordWrap(True)

        self.save_button = PrimaryPushButton(translator.tr("panel.save"), self)
        self.save_button.setEnabled(False)
        self.save_button.clicked.connect(self._accept)
        cancel = PushButton(translator.tr("panel.cancel"), self)
        cancel.clicked.connect(self.reject)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.save_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(BodyLabel(translator.tr("panel.hotkey.explain"), self))
        layout.addWidget(self.capture)
        layout.addWidget(self.message)
        layout.addLayout(buttons)
        self.capture.setFocus()

    def try_combination(self, text: str) -> None:
        """Vérifie une combinaison et met à jour le message et le bouton."""
        self.result_text = None
        self.save_button.setEnabled(False)
        try:
            hotkey = Hotkey.parse(text)
        except HotkeyError:
            self.capture.setText(text.replace("+", " + "))
            self.message.setText(self._tr.tr("panel.hotkey.need_modifier"))
            return

        label = hotkey.display(self._tr.tr("key.space"), self._tr.tr("key.shift"))
        self.capture.setText(label)
        if hotkey == self._current:
            self.message.setText(self._tr.tr("panel.hotkey.same"))
            return
        availability = check_available(hotkey)
        if availability is not RegisterResult.OK:
            self.message.setText(self._tr.tr("hotkey.conflict", combo=label))
            return
        if hotkey.is_known_windows_shortcut:
            self.message.setText(self._tr.tr("hotkey.windows_shortcut", combo=label))
        else:
            self.message.setText(self._tr.tr("panel.hotkey.ok"))
        self.result_text = hotkey.to_string()
        self.save_button.setEnabled(True)

    def _accept(self) -> None:
        if self.result_text:
            self.accept()
