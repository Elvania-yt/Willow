"""Fenêtre du panneau de contrôle : une page par section.

Le panneau ne fait qu'écrire dans les réglages. C'est l'application qui
écoute les réglages et applique les changements (langue, raccourci…).
"""

from __future__ import annotations

import logging
import os
from typing import Callable

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog

from willow import GITHUB_REPO, __version__
from willow.core import forbidden
from willow.core.hotkey import Hotkey, HotkeyError
from willow.core.i18n import Translator
from willow.core.paths import logs_dir
from willow.core.report import report_mailto
from willow.core.settings import Settings
from willow.ui.fluent import FluentIcon, FluentWindow, MessageBox
from willow.ui.icons import app_icon
from willow.ui import account as account_service
from willow.ui.panel.account_page import AccountPage
from willow.ui.panel.cards import ButtonCard, ComboCard, SettingsPage, SwitchCard
from willow.ui.panel.contacts_page import ContactsPage
from willow.ui.panel.hotkey_dialog import HotkeyDialog
from willow.ui.panel.shortcuts_page import ShortcutsPage
from willow.ui.panel.update_card import UpdateCard
from willow.ui.panel.voice_page import VoicePage

def guide_url(repo: str = GITHUB_REPO) -> str:
    return f"https://github.com/{repo}#readme"


log = logging.getLogger("willow.panel")


class SettingsWindow(FluentWindow):
    quit_requested = Signal()

    def __init__(self, settings: Settings, translator: Translator,
                 current_hotkey: Callable[[], Hotkey | None],
                 clear_history: Callable[[], None] | None = None,
                 pick_folder: Callable[[], str | None] | None = None,
                 ask_yes_no: Callable[[str, str], bool] | None = None,
                 voice=None, voice_page_options: dict | None = None, downloader=None,
                 shortcut_checker=None, shortcut_editor=None, updater=None, account=None):
        super().__init__()
        self._settings = settings
        self._tr = translator
        self._current_hotkey = current_hotkey
        self._clear_history = clear_history or (lambda: None)
        self._pick_folder = pick_folder or self._choose_folder
        self._ask_yes_no = ask_yes_no or self._message_box
        self._updater = updater

        self.setWindowTitle(translator.tr("panel.title"))
        self.setWindowIcon(app_icon())
        self.resize(900, 640)

        self.general_page = self._build_general()
        self.voice_page = VoicePage(settings, translator, voice, downloader=downloader,
                                    **(voice_page_options or {}))
        self.shortcuts_page = ShortcutsPage(settings, translator, shortcut_checker,
                                            self._ask_yes_no, shortcut_editor)
        self.contacts_page = ContactsPage(settings, translator, self._ask_yes_no)
        self.personality_page = self._build_personality()
        self.intelligence_page = self._build_intelligence()
        self.files_page = self._build_files()
        self.privacy_page = self._build_privacy()
        self.help_page = self._build_help()
        # Pas de compte en ligne connu de cette version : pas de page.
        self.account_page = (AccountPage(translator, account) if account is not None
                             and account.state != account_service.OFF else None)

        tr = translator.tr
        self.addSubInterface(self.general_page, FluentIcon.SETTING, tr("panel.general"))
        self.addSubInterface(self.voice_page, FluentIcon.MICROPHONE, tr("panel.voice"))
        self.addSubInterface(self.shortcuts_page, FluentIcon.LINK, tr("panel.shortcuts"))
        self.addSubInterface(self.contacts_page, FluentIcon.SEND, tr("panel.contacts"))
        self.addSubInterface(self.personality_page, FluentIcon.CHAT, tr("panel.personality"))
        self.addSubInterface(self.intelligence_page, FluentIcon.ROBOT, tr("panel.intelligence"))
        self.addSubInterface(self.files_page, FluentIcon.FOLDER, tr("panel.files"))
        self.addSubInterface(self.privacy_page, FluentIcon.VPN, tr("panel.privacy"))
        if self.account_page is not None:
            self.addSubInterface(self.account_page, FluentIcon.PEOPLE, tr("panel.account"))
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
        self.autostart_card = ComboCard(
            FluentIcon.POWER_BUTTON, tr("panel.autostart"), tr("panel.autostart.desc"),
            [(tr("panel.autostart.delayed"), "delayed", True),
             (tr("panel.autostart.immediate"), "immediate", True),
             (tr("panel.autostart.never"), "never", True)],
            self._settings.get("general.autostart"),
            self._set_autostart,
        )
        self.delay_card = ComboCard(
            FluentIcon.STOP_WATCH, tr("panel.autostart_delay"), tr("panel.autostart_delay.desc"),
            [(tr("panel.seconds", n=s) if s < 60 else tr("panel.minutes", n=s // 60), s, True)
             for s in self._delay_options()],
            self._settings.get("general.autostart_delay"),
            lambda value: self._settings.set("general.autostart_delay", value),
        )
        self.delay_card.setEnabled(self._settings.get("general.autostart") == "delayed")
        self.quit_card = ButtonCard(
            FluentIcon.POWER_BUTTON, tr("panel.quit"), tr("panel.quit.desc"),
            tr("panel.quit.button"), self.quit_requested.emit,
        )
        page.add_group(tr("panel.general"), [self.language_card, self.hotkey_card,
                                             self.autostart_card, self.delay_card,
                                             self.quit_card])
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

    def _build_files(self) -> SettingsPage:
        tr = self._tr.tr
        page = SettingsPage("files")
        self.add_folder_card = ButtonCard(
            FluentIcon.FOLDER_ADD, tr("panel.forbidden"), tr("panel.forbidden.desc"),
            tr("panel.forbidden.add"), self.add_forbidden_folder,
        )
        page.add_group(tr("panel.files"), [self.add_folder_card])
        self.folders_group = page.add_group(tr("panel.forbidden.list"), self._folder_cards())
        return page

    def _folder_cards(self) -> list[ButtonCard]:
        tr = self._tr.tr
        folders = self._forbidden_folders()
        if not folders:
            return [ButtonCard(FluentIcon.INFO, tr("panel.forbidden.none"), None,
                               tr("panel.forbidden.add"), self.add_forbidden_folder)]
        return [ButtonCard(FluentIcon.FOLDER, folder, None, tr("panel.forbidden.remove"),
                           lambda f=folder: self.remove_forbidden_folder(f))
                for folder in folders]

    def _refresh_folders(self) -> None:
        self.folders_group = self.files_page.replace_group(
            self.folders_group, self._tr.tr("panel.forbidden.list"), self._folder_cards())

    def _build_privacy(self) -> SettingsPage:
        tr = self._tr.tr
        page = SettingsPage("privacy")
        self.history_card = SwitchCard(
            FluentIcon.HISTORY, tr("panel.history"), tr("panel.history.desc"),
            bool(self._settings.get("privacy.history_enabled")),
            lambda value: self._settings.set("privacy.history_enabled", value),
            tr("panel.on"), tr("panel.off"),
        )
        self.clear_history_card = ButtonCard(
            FluentIcon.DELETE, tr("panel.clear_history"), tr("panel.clear_history.desc"),
            tr("panel.clear_history.button"), self.clear_history,
        )
        page.add_group(tr("panel.privacy"), [self.history_card, self.clear_history_card])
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
        cards = [self.version_card, self.report_card, self.logs_card]
        if GITHUB_REPO:
            self.guide_card = ButtonCard(
                FluentIcon.HELP, tr("panel.guide"), tr("panel.guide.desc"),
                tr("panel.guide.button"), self.open_guide,
            )
            cards.insert(1, self.guide_card)
        page.add_group(tr("panel.help"), cards)
        self.update_card = UpdateCard(self._tr, self._updater)
        self.update_auto_card = SwitchCard(
            FluentIcon.SYNC, tr("panel.updates.auto"), tr("panel.updates.auto.desc"),
            bool(self._settings.get("updates.check")),
            lambda value: self._settings.set("updates.check", value),
            tr("panel.on"), tr("panel.off"),
        )
        page.add_group(tr("panel.updates"), [self.update_card, self.update_auto_card])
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

    def _delay_options(self) -> list[int]:
        options = [10, 30, 60, 120, 300]
        current = self._settings.get("general.autostart_delay")
        return sorted(set(options) | {current})

    def _set_autostart(self, value: str) -> None:
        self._settings.set("general.autostart", value)
        self.delay_card.setEnabled(value == "delayed")

    def _forbidden_folders(self) -> list[str]:
        return list(self._settings.get(forbidden.SETTING) or [])

    def add_forbidden_folder(self) -> None:
        folder = self._pick_folder()
        if not folder:
            return
        folder = os.path.normpath(folder)
        folders = self._forbidden_folders()
        if any(forbidden.is_inside(folder, f) for f in folders):
            return  # déjà interdit (lui-même ou un dossier parent)
        # Un dossier parent remplace ses sous-dossiers déjà listés.
        folders = [f for f in folders if not forbidden.is_inside(f, folder)] + [folder]
        self._settings.set(forbidden.SETTING, folders)
        log.info("Dossier interdit ajouté (%d au total)", len(folders))
        self._refresh_folders()

    def remove_forbidden_folder(self, folder: str) -> None:
        folders = [f for f in self._forbidden_folders() if f != folder]
        self._settings.set(forbidden.SETTING, folders)
        log.info("Dossier interdit retiré (%d au total)", len(folders))
        self._refresh_folders()

    def clear_history(self) -> None:
        tr = self._tr.tr
        if self._ask_yes_no(tr("panel.clear_history"), tr("panel.clear_history.confirm")):
            self._clear_history()

    def _choose_folder(self) -> str | None:
        return QFileDialog.getExistingDirectory(self, self._tr.tr("panel.forbidden.add")) or None

    def _message_box(self, title: str, text: str) -> bool:
        box = MessageBox(title, text, self)
        box.yesButton.setText(self._tr.tr("dialog.yes"))
        box.cancelButton.setText(self._tr.tr("dialog.no"))
        return bool(box.exec())

    def open_logs(self) -> None:
        os.startfile(logs_dir())

    def open_guide(self) -> None:
        """Le mode d'emploi, sur la page du dépôt (ouvert par le navigateur, pas par Willow)."""
        QDesktopServices.openUrl(QUrl(guide_url()))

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
        for page in (self.general_page, self.voice_page, self.shortcuts_page, self.contacts_page,
                     self.personality_page, self.intelligence_page,
                     self.files_page, self.privacy_page, self.account_page, self.help_page):
            if page is not None and page.objectName() == name:
                self.switchTo(page)

    def closeEvent(self, event) -> None:
        self.voice_page.close_page()  # le test du micro ne survit pas à la fenêtre
        super().closeEvent(event)
