"""Assistant du premier lancement : langue, raccourci, démarrage, dossiers interdits.

(Le mode d'écoute et le test du micro arrivent avec la voix, en V1.5.)
Les choix ne sont enregistrés qu'à la fin ; fermer la fenêtre garde les
valeurs par défaut. Dans les deux cas, l'assistant ne revient plus : tout se
règle ensuite dans le panneau.
"""

from __future__ import annotations

import os
from typing import Callable

from PySide6.QtWidgets import QDialog, QFileDialog, QGridLayout, QHBoxLayout, QVBoxLayout

from willow.core import forbidden
from willow.core.hotkey import Hotkey, HotkeyError
from willow.core.i18n import Translator
from willow.core.settings import Settings
from willow.ui.fluent import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    PrimaryPushButton,
    PushButton,
    SubtitleLabel,
)
from willow.ui.icons import app_icon
from willow.ui.panel.hotkey_dialog import HotkeyDialog


class FirstRunDialog(QDialog):
    def __init__(self, settings: Settings, translator: Translator,
                 current_hotkey: Callable[[], Hotkey | None] = lambda: None,
                 pick_folder: Callable[[], str | None] | None = None,
                 choose_hotkey: Callable[[], str | None] | None = None, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._tr = translator
        self._current_hotkey = current_hotkey
        self._pick_folder = pick_folder or self._choose_folder
        self._choose_hotkey = choose_hotkey or self._hotkey_dialog
        self.hotkey_text: str = settings.get("general.hotkey")
        self.folders: list[str] = list(settings.get(forbidden.SETTING) or [])
        tr = translator.tr

        self.setWindowTitle(tr("first_run.title"))
        self.setWindowIcon(app_icon())
        self.setMinimumWidth(640)

        title = SubtitleLabel(tr("first_run.welcome"), self)
        intro = BodyLabel(tr("first_run.intro"), self)
        intro.setWordWrap(True)

        self.language = ComboBox(self)
        for label, value in ((tr("panel.language.auto"), "auto"), ("Français", "fr"),
                             ("English", "en")):
            self.language.addItem(label, userData=value)
        self._select(self.language, settings.get("general.language"))

        self.hotkey_label = BodyLabel(self._hotkey_display(), self)
        change = PushButton(tr("panel.change"), self)
        change.clicked.connect(lambda *_: self.change_hotkey())
        hotkey_row = QHBoxLayout()
        hotkey_row.addWidget(self.hotkey_label, 1)
        hotkey_row.addWidget(change)

        self.autostart = ComboBox(self)
        for key in ("delayed", "immediate", "never"):
            self.autostart.addItem(tr(f"panel.autostart.{key}"), userData=key)
        self._select(self.autostart, settings.get("general.autostart"))

        self.folders_label = CaptionLabel(self)
        self.folders_label.setWordWrap(True)
        add_folder = PushButton(tr("panel.forbidden.add"), self)
        add_folder.clicked.connect(lambda *_: self.add_folder())
        self._refresh_folders()

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)
        grid.addWidget(BodyLabel(tr("panel.language"), self), 0, 0)
        grid.addWidget(self.language, 0, 1)
        grid.addWidget(BodyLabel(tr("panel.hotkey"), self), 1, 0)
        grid.addLayout(hotkey_row, 1, 1)
        grid.addWidget(BodyLabel(tr("panel.autostart"), self), 2, 0)
        grid.addWidget(self.autostart, 2, 1)
        grid.addWidget(BodyLabel(tr("panel.forbidden"), self), 3, 0)
        grid.addWidget(add_folder, 3, 1)
        grid.addWidget(self.folders_label, 4, 0, 1, 2)

        self.start_button = PrimaryPushButton(tr("first_run.start"), self)
        self.start_button.clicked.connect(lambda *_: self.finish())
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.start_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        layout.addWidget(title)
        layout.addWidget(intro)
        layout.addLayout(grid)
        layout.addWidget(CaptionLabel(tr("first_run.later"), self))
        layout.addLayout(buttons)

    # --- Actions ------------------------------------------------------------------

    def change_hotkey(self) -> None:
        text = self._choose_hotkey()
        if text:
            self.hotkey_text = text
            self.hotkey_label.setText(self._hotkey_display())

    def add_folder(self) -> None:
        folder = self._pick_folder()
        if not folder:
            return
        folder = os.path.normpath(folder)
        if any(forbidden.is_inside(folder, f) for f in self.folders):
            return
        self.folders = [f for f in self.folders if not forbidden.is_inside(f, folder)] + [folder]
        self._refresh_folders()

    def finish(self) -> None:
        """Enregistre les choix et ferme l'assistant."""
        s = self._settings
        s.set("general.language", self.language.currentData())
        s.set("general.autostart", self.autostart.currentData())
        s.set(forbidden.SETTING, self.folders)
        s.set("general.hotkey", self.hotkey_text)
        s.set("general.first_run_done", True)
        self.accept()

    def done(self, result: int) -> None:
        # Fermée sans « C'est parti » : valeurs par défaut, et on ne redemande pas.
        self._settings.set("general.first_run_done", True)
        super().done(result)

    # --- Interne ------------------------------------------------------------------

    @staticmethod
    def _select(combo: ComboBox, value) -> None:
        for index in range(combo.count()):
            if combo.itemData(index) == value:
                combo.setCurrentIndex(index)

    def _hotkey_display(self) -> str:
        try:
            hotkey = Hotkey.parse(self.hotkey_text)
        except HotkeyError:
            return self.hotkey_text
        return hotkey.display(self._tr.tr("key.space"), self._tr.tr("key.shift"))

    def _refresh_folders(self) -> None:
        tr = self._tr.tr
        self.folders_label.setText("\n".join(self.folders) if self.folders
                                   else tr("panel.forbidden.none"))

    def _choose_folder(self) -> str | None:
        return QFileDialog.getExistingDirectory(self, self._tr.tr("panel.forbidden.add")) or None

    def _hotkey_dialog(self) -> str | None:
        dialog = HotkeyDialog(self._tr, self._current_hotkey(), self)
        return dialog.result_text if dialog.exec() else None
