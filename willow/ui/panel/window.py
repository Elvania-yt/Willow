"""Fenêtre du panneau de contrôle : une page par section.

Le panneau ne fait qu'écrire dans les réglages. C'est l'application qui
écoute les réglages et applique les changements (langue, raccourci…). Les
sections des étapes suivantes (Fichiers, Confidentialité…) s'ajoutent ici.
"""

from __future__ import annotations

import logging
import os
from typing import Callable

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices

from willow import __version__
from willow.core.hotkey import Hotkey, HotkeyError
from willow.core.i18n import Translator
from willow.core.paths import logs_dir
from willow.core.report import report_mailto
from willow.core.settings import Settings
from willow.ui.fluent import FluentIcon, FluentWindow
from willow.ui.icons import app_icon
from willow.ui.panel.cards import ButtonCard, ComboCard, SettingsPage
from willow.ui.panel.hotkey_dialog import HotkeyDialog

log = logging.getLogger("willow.panel")


class SettingsWindow(FluentWindow):
    quit_requested = Signal()

    def __init__(self, settings: Settings, translator: Translator,
                 current_hotkey: Callable[[], Hotkey | None]):
        super().__init__()
        self._settings = settings
        self._tr = translator
        self._current_hotkey = current_hotkey

        self.setWindowTitle(translator.tr("panel.title"))
        self.setWindowIcon(app_icon())
        self.resize(900, 640)

        self.general_page = self._build_general()
        self.personality_page = self._build_personality()
        self.intelligence_page = self._build_intelligence()
        self.help_page = self._build_help()

        tr = translator.tr
        self.addSubInterface(self.general_page, FluentIcon.SETTING, tr("panel.general"))
        self.addSubInterface(self.personality_page, FluentIcon.CHAT, tr("panel.personality"))
        self.addSubInterface(self.intelligence_page, FluentIcon.ROBOT, tr("panel.intelligence"))
        self.addSubInterface(self.help_page, FluentIcon.HELP, tr("panel.help"))

    # --- Pages ------------------------------------------------------------------

    def _build_general(self) -> SettingsPage:
        tr = self._tr.tr
        page = SettingsPage("general")
        self.language_card = ComboCard(
            FluentIcon.LANGUAGE, tr("panel.language"), tr("panel.language.desc"),
            [(tr("panel.language.auto"), "auto", True), ("Français", "fr", True),
             ("English", "en", True)],
            self._settings.get("general.language"),
            lambda value: self._settings.set("general.language", value),
        )
        self.hotkey_card = ButtonCard(
            FluentIcon.COMMAND_PROMPT, tr("panel.hotkey"), self._hotkey_text(),
            tr("panel.change"), self.change_hotkey,
        )
        self.quit_card = ButtonCard(
            FluentIcon.POWER_BUTTON, tr("panel.quit"), tr("panel.quit.desc"),
            tr("panel.quit.button"), self.quit_requested.emit,
        )
        page.add_group(tr("panel.general"), [self.language_card, self.hotkey_card, self.quit_card])
        return page

    def _build_personality(self) -> SettingsPage:
        tr = self._tr.tr
        page = SettingsPage("personality")
        self.tone_card = ComboCard(
            FluentIcon.CHAT, tr("panel.tone"), tr("bar.placeholder"),
            [(tr("panel.tone.sober"), "sober", True), (tr("panel.tone.butler"), "butler", True),
             (tr("panel.tone.casual"), "casual", True)],
            self._settings.get("personality.tone"),
            lambda value: self._settings.set("personality.tone", value),
        )
        page.add_group(tr("panel.personality"), [self.tone_card])
        return page

    def _build_intelligence(self) -> SettingsPage:
        tr = self._tr.tr
        page = SettingsPage("intelligence")
        self.level_card = ComboCard(
            FluentIcon.ROBOT, tr("panel.level"), tr("panel.level.desc"),
            [(tr("panel.level.basic"), "basic", True),
             (tr("panel.level.local"), "local", False),
             (tr("panel.level.online"), "online", False)],
            self._settings.get("intelligence.level"),
            lambda value: self._settings.set("intelligence.level", value),
        )
        page.add_group(tr("panel.intelligence"), [self.level_card])
        return page

    def _build_help(self) -> SettingsPage:
        tr = self._tr.tr
        page = SettingsPage("help")
        self.report_card = ButtonCard(
            FluentIcon.FEEDBACK, tr("panel.report"), tr("panel.report.desc"),
            tr("panel.report.button"), self.report_problem,
        )
        self.logs_card = ButtonCard(
            FluentIcon.FOLDER, tr("panel.logs"), tr("panel.logs.desc"),
            tr("panel.logs.button"), self.open_logs,
        )
        self.version_card = ButtonCard(
            FluentIcon.INFO, tr("panel.version"), f"Willow {__version__}",
            tr("panel.version.copy"), self._copy_version,
        )
        page.add_group(tr("panel.help"), [self.version_card, self.report_card, self.logs_card])
        return page

    # --- Actions ----------------------------------------------------------------

    def _hotkey_text(self) -> str:
        try:
            hotkey = Hotkey.parse(self._settings.get("general.hotkey"))
        except HotkeyError:
            return self._settings.get("general.hotkey")
        return hotkey.display(self._tr.tr("key.space"), self._tr.tr("key.shift"))

    def change_hotkey(self) -> None:
        dialog = HotkeyDialog(self._tr, self._current_hotkey(), self)
        if dialog.exec() and dialog.result_text:
            self._settings.set("general.hotkey", dialog.result_text)
            self.hotkey_card.setContent(self._hotkey_text())

    def open_logs(self) -> None:
        os.startfile(logs_dir())

    def report_problem(self) -> None:
        url = report_mailto(self._tr.tr("report.subject"), self._tr.tr("report.body"))
        QDesktopServices.openUrl(QUrl(url))
        self.open_logs()

    def _copy_version(self) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(f"Willow {__version__}")

    def current_page_name(self) -> str:
        return self.stackedWidget.currentWidget().objectName()

    def show_page(self, name: str) -> None:
        for page in (self.general_page, self.personality_page, self.intelligence_page, self.help_page):
            if page.objectName() == name:
                self.switchTo(page)
