"""Barre de texte de Willow.

Une bulle sans bordure qui s'ouvre dans le coin de l'écran où se trouve la
souris, du côté de la barre des tâches (en bas à droite le plus souvent). Elle
affiche la réponse de Willow sous la saisie : un texte, une erreur, une
question oui/non ou une liste de choix.

Échap ou un clic ailleurs la ferme. Flèches haut/bas : commandes précédentes.
"""

from __future__ import annotations

import ctypes
from enum import Enum

from PySide6.QtCore import (
    QEvent, QPoint, QRect, QRectF, QSize, Qt, QVariantAnimation, Signal,
)
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QKeyEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from willow.core.i18n import Translator
from willow.ui.fluent import (
    BodyLabel, LineEdit, PrimaryPushButton, ProgressBar, PushButton, isDarkTheme, themeColor,
)

BAR_WIDTH = 440
MARGIN = 12
RADIUS = 10
HISTORY_SIZE = 30
PULSE_MS = 1200  # signal de réveil : le contour s'allume, puis s'éteint


class TaskbarEdge(Enum):
    BOTTOM = "bottom"
    TOP = "top"
    LEFT = "left"
    RIGHT = "right"


def taskbar_edge(screen: QRect, available: QRect) -> TaskbarEdge:
    """Côté de la barre des tâches, déduit de la zone utilisable de l'écran."""
    if available.top() > screen.top():
        return TaskbarEdge.TOP
    if available.left() > screen.left():
        return TaskbarEdge.LEFT
    if available.right() < screen.right():
        return TaskbarEdge.RIGHT
    return TaskbarEdge.BOTTOM  # aussi quand la barre des tâches se masque toute seule


def bar_position(screen: QRect, available: QRect, size: QSize, margin: int = MARGIN) -> QPoint:
    """Coin haut-gauche de la barre, collée au coin de l'icône Willow."""
    edge = taskbar_edge(screen, available)
    if edge is TaskbarEdge.LEFT:
        x = available.left() + margin
    else:
        x = available.right() - size.width() - margin + 1
    if edge is TaskbarEdge.TOP:
        y = available.top() + margin
    else:
        y = available.bottom() - size.height() - margin + 1
    return QPoint(x, y)


class CommandBar(QWidget):
    submitted = Signal(str)
    confirmed = Signal(bool)  # True = oui, False = non
    choice_selected = Signal(int)
    closed = Signal()
    typing_started = Signal()  # une touche tapée pendant l'écoute l'arrête

    def __init__(self, translator: Translator, parent: QWidget | None = None):
        super().__init__(parent)
        self._tr = translator
        self._history: list[str] = []
        self._history_index = 0
        self._was_active = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool  # pas de bouton dans la barre des tâches
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(BAR_WIDTH)

        self.edit = LineEdit(self)
        self.edit.setClearButtonEnabled(True)
        self.edit.returnPressed.connect(self._submit)
        self.edit.installEventFilter(self)
        self.edit.textEdited.connect(lambda _text: self.typing_started.emit())

        # Niveau du micro pendant l'écoute.
        self.level = ProgressBar(self)
        self.level.setRange(0, 100)
        self.level.setValue(0)
        self.level.hide()
        self._listening = False

        self._glow = 0.0
        self.pulse_animation = QVariantAnimation(self)
        self.pulse_animation.setDuration(PULSE_MS)
        self.pulse_animation.setStartValue(0.0)
        self.pulse_animation.setKeyValueAt(0.25, 1.0)
        self.pulse_animation.setEndValue(0.0)
        self.pulse_animation.valueChanged.connect(self._set_glow)

        self.response = BodyLabel(self)
        self.response.setWordWrap(True)
        self.response.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.response.hide()

        self.buttons = QWidget(self)
        self.buttons_layout = QVBoxLayout(self.buttons)
        self.buttons_layout.setContentsMargins(0, 0, 0, 0)
        self.buttons_layout.setSpacing(4)
        self.buttons.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        layout.addWidget(self.edit)
        layout.addWidget(self.level)
        layout.addWidget(self.response)
        layout.addWidget(self.buttons)

        self.retranslate()

    # --- Ouverture et fermeture ---------------------------------------------

    def open(self, activate: bool = True) -> None:
        """Ouvre la barre vide, sur l'écran de la souris.

        activate=False : sans prendre le clavier (ouverte par « Willow », pendant
        que l'utilisateur écrit peut-être ailleurs)."""
        self.stop_listening()
        self.edit.clear()
        self.clear_response()
        self._history_index = len(self._history)
        self._was_active = False
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, not activate)
        self.show()
        self._reposition()
        self.raise_()
        if activate:
            self.take_focus()

    def take_focus(self) -> None:
        self.activateWindow()
        self._force_foreground()
        self.edit.setFocus()

    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.open()

    def _force_foreground(self) -> None:
        # Windows refuse parfois de donner le focus à une fenêtre ouverte en
        # arrière-plan ; l'appel direct à l'API règle la plupart des cas.
        try:
            ctypes.windll.user32.SetForegroundWindow(int(self.winId()))
        except (AttributeError, OSError):
            pass

    def _reposition(self) -> None:
        self.adjustSize()
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        self.move(bar_position(screen.geometry(), screen.availableGeometry(), self.size()))

    # --- Réponses -------------------------------------------------------------

    def clear_response(self) -> None:
        self.response.clear()
        self.response.hide()
        self._clear_buttons()
        self.set_busy(False)
        if self.isVisible():
            self._reposition()

    def show_answer(self, text: str) -> None:
        self._show_text(text, error=False)

    def show_error(self, text: str) -> None:
        self._show_text(text, error=True)

    def show_confirmation(self, text: str) -> None:
        self._show_text(text, error=False, reposition=False)
        row = QWidget(self.buttons)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        yes = PrimaryPushButton(self._tr.tr("dialog.yes"), row)
        no = PushButton(self._tr.tr("dialog.no"), row)
        yes.clicked.connect(lambda: self._answered(lambda: self.confirmed.emit(True)))
        no.clicked.connect(lambda: self._answered(lambda: self.confirmed.emit(False)))
        row_layout.addStretch(1)
        row_layout.addWidget(no)
        row_layout.addWidget(yes)
        self.buttons_layout.addWidget(row)
        self.buttons.show()
        self._reposition()
        yes.setFocus()

    def show_choices(self, text: str, labels: list[str]) -> None:
        self._show_text(text, error=False, reposition=False)
        for index, label in enumerate(labels):
            button = PushButton(f"{index + 1}. {label}", self.buttons)
            button.setToolTip(label)
            button.clicked.connect(
                lambda _=False, i=index: self._answered(lambda: self.choice_selected.emit(i))
            )
            self.buttons_layout.addWidget(button)
        self.buttons.show()
        self._reposition()
        self.edit.setFocus()  # on peut aussi taper le numéro ou le nom

    # --- Signal de réveil --------------------------------------------------------

    def pulse(self) -> None:
        """Le contour s'illumine : Willow a entendu son nom."""
        self.pulse_animation.stop()
        self.pulse_animation.start()

    def _set_glow(self, value: float) -> None:
        self._glow = float(value)
        self.update()

    # --- Écoute -----------------------------------------------------------------

    @property
    def is_listening(self) -> bool:
        return self._listening

    def show_listening(self) -> None:
        """Le micro est ouvert : « Je t'écoute… » et la barre de niveau.

        Une question affichée reste visible : on peut y répondre de vive voix."""
        self._listening = True
        self.edit.clear()
        self.edit.setPlaceholderText(self._tr.tr("bar.listening"))
        self.level.setValue(0)
        self.level.show()
        if self.isVisible():
            self._reposition()

    def set_level(self, value: float) -> None:
        if self._listening:
            self.level.setValue(int(max(0.0, min(1.0, value)) * 100))

    def show_transcribing(self) -> None:
        if self._listening:
            self.edit.setPlaceholderText(self._tr.tr("bar.transcribing"))
            self.level.hide()
            self.set_busy(True)

    def stop_listening(self) -> None:
        """Fin de l'écoute (sans phrase) : la barre redevient une barre de texte."""
        if not self._listening:
            return
        self._listening = False
        self.level.hide()
        self.set_busy(False)
        self.retranslate()
        if self.isVisible():
            self._reposition()

    def show_heard(self, text: str) -> None:
        """Phrase comprise à l'oral : affichée dans la saisie, puis exécutée."""
        self.stop_listening()
        self._remember(text)
        self.edit.setText(text)
        self.edit.selectAll()  # taper la remplace
        self.set_busy(True)

    def set_busy(self, busy: bool) -> None:
        self.edit.setReadOnly(busy)

    def _answered(self, emit) -> None:
        """Un bouton de réponse a été cliqué : on retire les boutons (pas de
        double clic qui exécuterait deux fois) puis on transmet la réponse."""
        if not self.buttons.isVisible():
            return
        self._clear_buttons()
        self.set_busy(True)
        emit()

    def hideEvent(self, event) -> None:
        self.pulse_animation.stop()
        self._glow = 0.0
        self.stop_listening()
        self.closed.emit()
        super().hideEvent(event)

    def _show_text(self, text: str, error: bool, reposition: bool = True) -> None:
        self._clear_buttons()
        self.set_busy(False)
        self.response.setText(text)
        if error:
            self.response.setTextColor(QColor("#C42B1C"), QColor("#FF99A4"))
        else:
            self.response.setTextColor(QColor(0, 0, 0), QColor(255, 255, 255))
        self.response.show()
        if reposition:
            self._reposition()

    def _clear_buttons(self) -> None:
        while self.buttons_layout.count():
            item = self.buttons_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.buttons.hide()

    # --- Saisie ---------------------------------------------------------------

    def _submit(self) -> None:
        text = self.edit.text().strip()
        if not text or self.edit.isReadOnly():
            return
        self._remember(text)
        self.edit.clear()
        self.set_busy(True)
        self.submitted.emit(text)

    def _remember(self, text: str) -> None:
        if not self._history or self._history[-1] != text:
            self._history.append(text)
            del self._history[:-HISTORY_SIZE]
        self._history_index = len(self._history)

    def clear_history(self) -> None:
        """Bouton « Effacer l'historique » : oublie aussi les commandes de la session."""
        self._history.clear()
        self._history_index = 0

    def _browse_history(self, step: int) -> None:
        if not self._history:
            return
        self._history_index = max(0, min(len(self._history), self._history_index + step))
        if self._history_index == len(self._history):
            self.edit.clear()
        else:
            self.edit.setText(self._history[self._history_index])

    def eventFilter(self, obj, event) -> bool:
        if obj is self.edit and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Up:
                self._browse_history(-1)
                return True
            if key == Qt.Key.Key_Down:
                self._browse_history(+1)
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def changeEvent(self, event) -> None:
        # Un clic ailleurs ferme la barre, mais seulement si elle a bien eu le
        # focus : sinon elle disparaîtrait aussitôt ouverte quand Windows
        # refuse de lui donner la main.
        if event.type() == QEvent.Type.ActivationChange:
            if self.isActiveWindow():
                self._was_active = True
            elif self._was_active and self.isVisible():
                self.hide()
        super().changeEvent(event)

    def retranslate(self) -> None:
        key = "bar.listening" if self._listening else "bar.placeholder"
        self.edit.setPlaceholderText(self._tr.tr(key))

    # --- Dessin ---------------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)
        if isDarkTheme():
            background, border = QColor(32, 32, 32, 245), QColor(255, 255, 255, 30)
        else:
            background, border = QColor(249, 249, 249, 248), QColor(0, 0, 0, 30)
        painter.fillPath(path, background)
        painter.setPen(border)
        painter.drawPath(path)
        if self._glow > 0:
            glow = QColor(themeColor())
            glow.setAlphaF(min(1.0, self._glow))
            painter.setPen(QPen(glow, 3))
            inner = QRectF(self.rect()).adjusted(2, 2, -2, -2)
            painter.drawRoundedRect(inner, RADIUS - 1, RADIUS - 1)
