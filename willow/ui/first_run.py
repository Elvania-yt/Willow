"""Assistant du premier lancement : langue, raccourci, démarrage, dossiers
interdits, et la voix (mode, micro et son test, téléchargement des modèles).

Le bouton « Télécharger » est le consentement au téléchargement des modèles ;
le téléchargement continue après la fermeture de l'assistant. Les choix ne sont enregistrés qu'à la fin ; fermer la fenêtre garde les
valeurs par défaut. Dans les deux cas, l'assistant ne revient plus : tout se
règle ensuite dans le panneau.
"""

from __future__ import annotations

import os
from typing import Callable

from PySide6.QtCore import Signal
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
    ProgressBar,
    PushButton,
    SubtitleLabel,
)
from willow.ui.icons import app_icon
from willow.ui.panel.hotkey_dialog import HotkeyDialog
from willow.ui.voice_tools import MicLevelTest, ModelDownloader
from willow.voice import audio, models
from willow.voice.wake import LISTEN_MODES, listen_mode, set_listen_mode


class FirstRunDialog(QDialog):
    account_requested = Signal()  # « J'ai déjà un compte » : ouvrir la page Compte

    def __init__(self, settings: Settings, translator: Translator,
                 current_hotkey: Callable[[], Hotkey | None] = lambda: None,
                 pick_folder: Callable[[], str | None] | None = None,
                 choose_hotkey: Callable[[], str | None] | None = None,
                 downloader: ModelDownloader | None = None,
                 microphones: Callable[[], list] | None = None,
                 mic_factory=None, with_account: bool = False, parent=None):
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

        self._build_voice(downloader, microphones, mic_factory)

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
        grid.addWidget(BodyLabel(tr("panel.voice.mode"), self), 5, 0)
        grid.addWidget(self.voice_mode, 5, 1)
        grid.addWidget(BodyLabel(tr("panel.voice.mic"), self), 6, 0)
        grid.addLayout(self.mic_row, 6, 1)
        grid.addWidget(self.mic_error, 7, 1)
        grid.addWidget(BodyLabel(tr("panel.voice.models"), self), 8, 0)
        grid.addLayout(self.models_row, 8, 1)

        self.start_button = PrimaryPushButton(tr("first_run.start"), self)
        self.start_button.clicked.connect(lambda *_: self.finish())
        self.account_button = PushButton(tr("first_run.account"), self)
        self.account_button.clicked.connect(lambda *_: self.finish_with_account())
        self.account_button.setVisible(with_account)
        buttons = QHBoxLayout()
        buttons.addWidget(self.account_button)
        buttons.addStretch(1)
        buttons.addWidget(self.start_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        layout.addWidget(title)
        layout.addWidget(intro)
        layout.addLayout(grid)
        note = CaptionLabel(tr("first_run.voice_note"), self)
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addLayout(buttons)

    def _build_voice(self, downloader, microphones, mic_factory) -> None:
        tr = self._tr.tr
        self.voice_mode = ComboBox(self)
        for key in LISTEN_MODES:
            self.voice_mode.addItem(tr(f"panel.voice.mode.{key}"), userData=key)
        self._select(self.voice_mode, listen_mode(self._settings))

        self.microphone = ComboBox(self)
        self.microphone.addItem(tr("panel.voice.mic.default"), userData="")
        try:
            names = [m.name for m in (microphones or audio.list_microphones)()]
        except Exception:
            names = []
        for name in names:
            self.microphone.addItem(name, userData=name)
        self._select(self.microphone, self._settings.get("voice.microphone"))
        self.mic_test = MicLevelTest(mic_factory, self)
        self.mic_test.level.connect(self._on_mic_level)
        self.mic_test.stopped.connect(self._on_mic_test_stopped)
        self.mic_button = PushButton(tr("panel.voice.mic_test.start"), self)
        self.mic_button.clicked.connect(lambda *_: self.toggle_mic_test())
        self.mic_level = ProgressBar(self)
        self.mic_level.setRange(0, 100)
        self.mic_level.setFixedWidth(100)
        self.mic_level.hide()
        self.mic_error = CaptionLabel(tr("voice.mic_error"), self)
        self.mic_error.setWordWrap(True)
        self.mic_error.hide()
        self.mic_row = QHBoxLayout()
        self.mic_row.addWidget(self.microphone, 1)
        self.mic_row.addWidget(self.mic_level)
        self.mic_row.addWidget(self.mic_button)

        self.downloader = downloader or ModelDownloader(parent=self)
        self.downloader.progress.connect(self._on_download_progress)
        self.downloader.finished.connect(self._on_download_finished)
        self.models_label = CaptionLabel(self)
        self.models_label.setWordWrap(True)
        self.models_bar = ProgressBar(self)
        self.models_bar.setFixedWidth(100)
        self.models_bar.hide()
        self.download_button = PushButton(tr("panel.voice.models.download"), self)
        self.download_button.clicked.connect(lambda *_: self.toggle_download())
        self.models_row = QHBoxLayout()
        self.models_row.addWidget(self.models_label, 1)
        self.models_row.addWidget(self.models_bar)
        self.models_row.addWidget(self.download_button)
        self._refresh_models()
        if self.downloader.running:
            self._show_downloading()

    # --- Voix -----------------------------------------------------------------------

    def _refresh_models(self) -> None:
        tr = self._tr.tr
        todo = models.missing()
        size = round(sum(m.size for m in (todo or models.CATALOG)) / 1e6)
        key = "panel.voice.models.missing" if todo else "panel.voice.models.installed"
        self.models_label.setText(tr(key, size=size))
        self.download_button.setVisible(bool(todo))

    def toggle_download(self) -> None:
        if self.downloader.running:
            self.downloader.cancel()
        elif self.downloader.start():
            self._show_downloading()

    def _show_downloading(self) -> None:
        self.download_button.setText(self._tr.tr("panel.cancel"))
        self.models_bar.setValue(0)
        self.models_bar.show()

    def _on_download_progress(self, done: int, total: int) -> None:
        if total:
            self.models_bar.setValue(int(done * 100 / total))
            self.models_label.setText(self._tr.tr(
                "panel.voice.models.progress", done=round(done / 1e6), total=round(total / 1e6)))

    def _on_download_finished(self, result: str) -> None:
        self.models_bar.hide()
        self.download_button.setText(self._tr.tr("panel.voice.models.download"))
        self._refresh_models()
        if result == "failed":
            self.models_label.setText(self._tr.tr("panel.voice.models.failed"))

    def toggle_mic_test(self) -> None:
        if self.mic_test.running:
            self.mic_test.stop()
            return
        ok = self.mic_test.start(self.microphone.currentData())
        self.mic_error.setVisible(not ok)
        if not ok:
            return
        self.mic_level.setValue(0)
        self.mic_level.show()
        self.mic_button.setText(self._tr.tr("panel.voice.mic_test.stop"))

    def _on_mic_level(self, value: float) -> None:
        if self.mic_test.running:
            self.mic_level.setValue(int(value * 100))

    def _on_mic_test_stopped(self) -> None:
        self.mic_level.hide()
        self.mic_button.setText(self._tr.tr("panel.voice.mic_test.start"))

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
        set_listen_mode(s, self.voice_mode.currentData())
        s.set("voice.microphone", self.microphone.currentData())
        s.set("general.first_run_done", True)
        self.accept()

    def finish_with_account(self) -> None:
        """Garde les choix faits ici, puis passe à la connexion."""
        self.finish()
        self.account_requested.emit()

    def done(self, result: int) -> None:
        # Fermée sans « C'est parti » : valeurs par défaut, et on ne redemande pas.
        # Le micro se ferme ; un téléchargement lancé continue en arrière-plan.
        self.mic_test.stop()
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
