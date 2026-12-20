"""Fenêtre d'édition d'un raccourci perso : nom, phrases, étapes.

« Tester » montre ce que Willow comprend de chaque étape, sans rien lancer.
L'enregistrement est refusé tant qu'une étape n'est pas comprise ; une phrase
qui cache une commande de Willow demande confirmation (le raccourci passera avant).
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

from willow.core.i18n import Translator
from willow.core.shortcut_check import ShortcutChecker
from willow.core.shortcuts import (
    MAX_COMMAND,
    MAX_NAME,
    MAX_STEPS,
    MAX_WAIT,
    MIN_WAIT,
    Shortcut,
    Step,
    problems,
)
from willow.ui.fluent import (
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    LineEdit,
    PlainTextEdit,
    PrimaryPushButton,
    PushButton,
    ScrollArea,
    SpinBox,
    StrongBodyLabel,
    TransparentToolButton,
)


class StepRow(QWidget):
    """Une étape : une commande à écrire, ou une attente en secondes."""

    move_requested = Signal(object, int)  # (ligne, -1 vers le haut / +1 vers le bas)
    remove_requested = Signal(object)

    def __init__(self, translator: Translator, step: Step, parent=None):
        super().__init__(parent)
        tr = translator.tr
        self.is_wait = step.is_wait
        self.command_edit: LineEdit | None = None
        self.wait_box: SpinBox | None = None

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        if self.is_wait:
            self.wait_box = SpinBox(self)
            self.wait_box.setRange(MIN_WAIT, MAX_WAIT)
            self.wait_box.setValue(min(max(step.wait, MIN_WAIT), MAX_WAIT))
            top.addWidget(BodyLabel(tr("shortcuts.editor.wait_label"), self))
            top.addWidget(self.wait_box)
            top.addWidget(BodyLabel(tr("shortcuts.editor.seconds"), self))
            top.addStretch(1)
        else:
            self.command_edit = LineEdit(self)
            self.command_edit.setMaxLength(MAX_COMMAND)
            self.command_edit.setPlaceholderText(tr("shortcuts.editor.command.placeholder"))
            self.command_edit.setText(step.command)
            self.command_edit.textChanged.connect(self._clear_status)
            top.addWidget(self.command_edit, 1)

        self.up_button = TransparentToolButton(FluentIcon.UP, self)
        self.down_button = TransparentToolButton(FluentIcon.DOWN, self)
        self.remove_button = TransparentToolButton(FluentIcon.DELETE, self)
        self.up_button.setToolTip(tr("shortcuts.editor.up"))
        self.down_button.setToolTip(tr("shortcuts.editor.down"))
        self.remove_button.setToolTip(tr("shortcuts.editor.remove"))
        self.up_button.clicked.connect(self._up)
        self.down_button.clicked.connect(self._down)
        self.remove_button.clicked.connect(self._remove)
        for button in (self.up_button, self.down_button, self.remove_button):
            top.addWidget(button)

        self.status = CaptionLabel(self)
        self.status.setWordWrap(True)
        self.status.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(top)
        layout.addWidget(self.status)

    def step(self) -> Step:
        if self.is_wait:
            return Step(wait=self.wait_box.value())
        return Step(command=self.command_edit.text().strip())

    def set_status(self, text: str) -> None:
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def _clear_status(self, *_args) -> None:
        self.set_status("")

    def _up(self) -> None:
        self.move_requested.emit(self, -1)

    def _down(self) -> None:
        self.move_requested.emit(self, 1)

    def _remove(self) -> None:
        self.remove_requested.emit(self)


class ShortcutDialog(QDialog):
    def __init__(self, translator: Translator, checker: ShortcutChecker,
                 others: list[Shortcut], shortcut: Shortcut | None = None,
                 ask_yes_no: Callable[[str, str], bool] | None = None, parent=None):
        super().__init__(parent)
        self._tr = translator
        self._checker = checker
        self._others = list(others)
        self._original = shortcut
        self._ask_yes_no = ask_yes_no or (lambda _title, _text: True)
        self.result_shortcut: Shortcut | None = None
        self.rows: list[StepRow] = []
        tr = translator.tr

        self.setWindowTitle(tr("shortcuts.editor.title_edit" if shortcut
                               else "shortcuts.editor.title_new"))
        self.setMinimumSize(560, 600)

        self.name_edit = LineEdit(self)
        self.name_edit.setMaxLength(MAX_NAME)
        self.name_edit.setPlaceholderText(tr("shortcuts.editor.name.placeholder"))
        self.phrases_edit = PlainTextEdit(self)
        self.phrases_edit.setPlaceholderText(tr("shortcuts.editor.phrases.placeholder"))
        self.phrases_edit.setFixedHeight(96)

        self.steps_view = QWidget()
        self.steps_view.setObjectName("view")
        self.steps_layout = QVBoxLayout(self.steps_view)
        self.steps_layout.setContentsMargins(0, 0, 8, 0)
        self.steps_layout.setSpacing(10)
        self.steps_layout.addStretch(1)
        scroll = ScrollArea(self)
        scroll.setWidget(self.steps_view)
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea, #view { background: transparent; border: none; }")

        self.add_command_button = PushButton(FluentIcon.ADD, tr("shortcuts.editor.add_command"), self)
        self.add_wait_button = PushButton(FluentIcon.STOP_WATCH, tr("shortcuts.editor.add_wait"), self)
        self.test_button = PushButton(FluentIcon.PLAY, tr("shortcuts.editor.test"), self)
        self.add_command_button.clicked.connect(self.add_command)
        self.add_wait_button.clicked.connect(self.add_wait)
        self.test_button.clicked.connect(self.test_steps)
        step_buttons = QHBoxLayout()
        step_buttons.addWidget(self.add_command_button)
        step_buttons.addWidget(self.add_wait_button)
        step_buttons.addStretch(1)
        step_buttons.addWidget(self.test_button)

        self.message = CaptionLabel(self)
        self.message.setWordWrap(True)

        self.save_button = PrimaryPushButton(tr("panel.save"), self)
        self.save_button.clicked.connect(self.try_save)
        cancel = PushButton(tr("panel.cancel"), self)
        cancel.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.save_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(8)
        explain = BodyLabel(tr("shortcuts.editor.explain"), self)
        explain.setWordWrap(True)
        layout.addWidget(explain)
        layout.addSpacing(4)
        layout.addWidget(StrongBodyLabel(tr("shortcuts.editor.name"), self))
        layout.addWidget(self.name_edit)
        layout.addWidget(StrongBodyLabel(tr("shortcuts.editor.phrases"), self))
        layout.addWidget(self.phrases_edit)
        layout.addWidget(StrongBodyLabel(tr("shortcuts.editor.steps"), self))
        layout.addWidget(scroll, 1)
        layout.addLayout(step_buttons)
        layout.addWidget(self.message)
        layout.addLayout(buttons)

        if shortcut is not None:
            self.name_edit.setText(shortcut.name)
            self.phrases_edit.setPlainText("\n".join(shortcut.phrases))
            for step in shortcut.steps:
                self._add_row(step)
        else:
            self._add_row(Step(command=""))
        self.name_edit.setFocus()

    # --- Étapes -----------------------------------------------------------------

    def add_command(self, *_args) -> StepRow | None:
        return self._add_row(Step(command=""))

    def add_wait(self, *_args) -> StepRow | None:
        return self._add_row(Step(wait=5))

    def _add_row(self, step: Step) -> StepRow | None:
        if len(self.rows) >= MAX_STEPS:
            self.message.setText(self._tr.tr("shortcuts.error.step_count"))
            return None
        row = StepRow(self._tr, step, self.steps_view)
        row.move_requested.connect(self.move_row)
        row.remove_requested.connect(self.remove_row)
        self.rows.append(row)
        self._relayout()
        if row.command_edit is not None and self.isVisible():
            row.command_edit.setFocus()
        return row

    def move_row(self, row: StepRow, delta: int) -> None:
        index = self.rows.index(row)
        target = index + delta
        if 0 <= target < len(self.rows):
            self.rows[index], self.rows[target] = self.rows[target], self.rows[index]
            self._relayout()

    def remove_row(self, row: StepRow) -> None:
        self.rows.remove(row)
        self.steps_layout.removeWidget(row)
        row.hide()
        row.deleteLater()
        self._relayout()

    def _relayout(self) -> None:
        for row in self.rows:
            self.steps_layout.removeWidget(row)
        for index, row in enumerate(self.rows):
            self.steps_layout.insertWidget(index, row)
            row.up_button.setEnabled(index > 0)
            row.down_button.setEnabled(index < len(self.rows) - 1)
        full = len(self.rows) >= MAX_STEPS
        self.add_command_button.setEnabled(not full)
        self.add_wait_button.setEnabled(not full)

    # --- Vérifications ------------------------------------------------------------

    def current_shortcut(self) -> Shortcut:
        phrases = tuple(line.strip() for line in self.phrases_edit.toPlainText().splitlines()
                        if line.strip())
        steps = tuple(row.step() for row in self.rows)
        name = self.name_edit.text().strip()
        if self._original is not None:
            return Shortcut(name, phrases, steps, self._original.id)
        return Shortcut(name, phrases, steps)

    def test_steps(self, *_args) -> bool:
        """Montre sous chaque commande ce que Willow en comprend. Ne lance rien."""
        tr = self._tr.tr
        all_ok = True
        for row in self.rows:
            if row.is_wait:
                continue
            command = row.step().command
            if not command:
                row.set_status(tr("shortcuts.editor.step_empty"))
                all_ok = False
                continue
            check = self._checker.step(command)
            if check.ok:
                key = "shortcuts.editor.step_confirm" if check.confirm else "shortcuts.editor.step_ok"
                row.set_status(tr(key, command=check.understood_as or command))
                continue
            all_ok = False
            if check.nested:
                row.set_status(tr("shortcuts.editor.step_nested"))
            elif check.managing:
                row.set_status(tr("shortcuts.editor.step_managing"))
            elif check.suggestion:
                row.set_status(tr("shortcuts.editor.step_suggest", suggestion=check.suggestion))
            else:
                row.set_status(tr("shortcuts.editor.step_unknown"))
        self.message.setText(tr("shortcuts.editor.tested"))
        return all_ok

    def try_save(self, *_args) -> bool:
        tr = self._tr.tr
        shortcut = self.current_shortcut()
        keys = problems(shortcut, self._others, self._checker.reserved())
        if ("shortcuts.error.phrase_reserved" not in keys
                and any(self._checker.is_dialog_word(p) for p in shortcut.phrases)):
            keys.append("shortcuts.error.phrase_reserved")
        if keys:
            self.message.setText("\n".join(tr(key) for key in keys))
            return False
        if not self.test_steps():
            self.message.setText(tr("shortcuts.editor.steps_bad"))
            return False
        for phrase in shortcut.phrases:
            command = self._checker.conflict(phrase)
            if command and not self._ask_yes_no(
                    tr("shortcuts.editor.conflict_title"),
                    tr("shortcuts.editor.conflict", phrase=phrase, command=command)):
                self.message.setText("")
                return False
        self.result_shortcut = shortcut
        self.accept()
        return True
