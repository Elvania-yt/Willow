"""Page « Raccourcis perso » du panneau : liste, ajout, modification, suppression.

La liste se met à jour dès que le réglage change, même si le changement vient
du fil des commandes (« quand je dis X, fais Y ») : l'écouteur des réglages
passe par un signal Qt, qui ramène la mise à jour dans le fil de l'interface.
"""

from __future__ import annotations

import logging
import weakref
from typing import Callable

import shiboken6
from PySide6.QtCore import Signal

from willow.core import shortcuts
from willow.core.i18n import Translator
from willow.core.settings import Settings
from willow.core.shortcut_check import ShortcutChecker
from willow.core.shortcuts import MAX_SHORTCUTS, Shortcut
from willow.ui.fluent import FluentIcon, PushButton, SettingCard
from willow.ui.panel.cards import ButtonCard, SettingsPage
from willow.ui.panel.shortcut_dialog import ShortcutDialog

log = logging.getLogger("willow.panel")

MAX_SHOWN_PHRASES = 3


class ShortcutCard(SettingCard):
    """Un raccourci de la liste, avec « Modifier » et « Supprimer »."""

    edit_requested = Signal(str)
    delete_requested = Signal(str)

    def __init__(self, translator: Translator, shortcut: Shortcut, parent=None):
        icon = FluentIcon.TILES if shortcut.is_routine else FluentIcon.LINK
        super().__init__(icon, shortcut.name, summary(translator, shortcut), parent)
        self.shortcut_id = shortcut.id
        self.edit_button = PushButton(translator.tr("panel.shortcuts.edit"), self)
        self.delete_button = PushButton(translator.tr("panel.shortcuts.delete"), self)
        self.edit_button.clicked.connect(self._edit)
        self.delete_button.clicked.connect(self._delete)
        self.hBoxLayout.addWidget(self.edit_button)
        self.hBoxLayout.addSpacing(8)
        self.hBoxLayout.addWidget(self.delete_button)
        self.hBoxLayout.addSpacing(16)

    def _edit(self) -> None:
        self.edit_requested.emit(self.shortcut_id)

    def _delete(self) -> None:
        self.delete_requested.emit(self.shortcut_id)


def summary(translator: Translator, shortcut: Shortcut) -> str:
    """« lance mon jeu », « start my game » → ouvre Steam   (ou · 4 étapes)."""
    phrases = ", ".join(f"« {p} »" for p in shortcut.phrases[:MAX_SHOWN_PHRASES])
    if len(shortcut.phrases) > MAX_SHOWN_PHRASES:
        phrases += ", …"
    if shortcut.is_routine:
        return translator.tr("panel.shortcuts.summary_routine", phrases=phrases,
                             count=len(shortcut.steps))
    return translator.tr("panel.shortcuts.summary_alias", phrases=phrases,
                         command=shortcut.steps[0].command)


class ShortcutsPage(SettingsPage):
    _changed = Signal()

    def __init__(self, settings: Settings, translator: Translator,
                 checker: ShortcutChecker | None = None,
                 ask_yes_no: Callable[[str, str], bool] | None = None,
                 editor: Callable[[Shortcut | None], Shortcut | None] | None = None,
                 parent=None):
        super().__init__("shortcuts", parent)
        self._settings = settings
        self._tr = translator
        self._checker = checker
        self._ask_yes_no = ask_yes_no or (lambda _title, _text: True)
        self._editor = editor or self._open_dialog
        tr = translator.tr

        self.add_card = ButtonCard(
            FluentIcon.ADD, tr("panel.shortcuts.add"), tr("panel.shortcuts.add.desc"),
            tr("panel.shortcuts.add.button"), self.add_shortcut,
        )
        self.add_group(tr("panel.shortcuts"), [self.add_card])
        self.cards: list[ShortcutCard] = []
        self.list_group = self.add_group(tr("panel.shortcuts.list"), self._list_cards())

        self._changed.connect(self.refresh)
        page = weakref.ref(self)

        def on_setting_changed(key: str, _value, page=page) -> None:
            # Peut venir d'un autre fil : on passe par le signal.
            alive = page()
            if key == shortcuts.SETTING and alive is not None and shiboken6.isValid(alive):
                alive._changed.emit()

        settings.subscribe(on_setting_changed)

    # --- Liste ------------------------------------------------------------------

    @property
    def checker(self) -> ShortcutChecker:
        if self._checker is None:
            self._checker = ShortcutChecker.standalone(self._settings, self._tr)
        return self._checker

    def items(self) -> list[Shortcut]:
        return shortcuts.load(self._settings)

    def _list_cards(self) -> list:
        items = self.items()
        self.add_card.button.setEnabled(len(items) < MAX_SHORTCUTS)
        if not items:
            self.cards = []
            return [ButtonCard(FluentIcon.INFO, self._tr.tr("panel.shortcuts.none"), None,
                               self._tr.tr("panel.shortcuts.add.button"), self.add_shortcut)]
        self.cards = []
        for item in items:
            card = ShortcutCard(self._tr, item)
            card.edit_requested.connect(self.edit_shortcut)
            card.delete_requested.connect(self.delete_shortcut)
            self.cards.append(card)
        return list(self.cards)

    def refresh(self) -> None:
        self.list_group = self.replace_group(self.list_group, self._tr.tr("panel.shortcuts.list"),
                                             self._list_cards())

    # --- Actions ----------------------------------------------------------------

    def add_shortcut(self) -> None:
        items = self.items()
        if len(items) >= MAX_SHORTCUTS:
            return
        created = self._editor(None)
        if created is not None:
            self._save(items + [created])

    def edit_shortcut(self, shortcut_id: str) -> None:
        items = self.items()
        current = next((s for s in items if s.id == shortcut_id), None)
        if current is None:
            return
        edited = self._editor(current)
        if edited is not None:
            # Relu : la liste a pu changer pendant que la fenêtre était ouverte.
            items = self.items()
            self._save([edited if s.id == shortcut_id else s for s in items]
                       if any(s.id == shortcut_id for s in items) else items + [edited])

    def delete_shortcut(self, shortcut_id: str) -> None:
        items = self.items()
        target = next((s for s in items if s.id == shortcut_id), None)
        if target is None:
            return
        tr = self._tr.tr
        if self._ask_yes_no(tr("panel.shortcuts.delete"),
                            tr("panel.shortcuts.delete.confirm", name=target.name)):
            self._save([s for s in items if s.id != shortcut_id])

    def _save(self, items: list[Shortcut]) -> None:
        try:
            shortcuts.save(self._settings, items)
        except ValueError:
            # Conflit avec un raccourci créé entre-temps : rien n'est perdu, on relit.
            log.warning("Raccourcis perso : enregistrement refusé (liste changée entre-temps)")
            self.refresh()
        # Sinon, l'écouteur des réglages rafraîchit la liste.

    def _open_dialog(self, shortcut: Shortcut | None) -> Shortcut | None:
        others = self.items()
        dialog = ShortcutDialog(self._tr, self.checker, others, shortcut,
                                self._ask_yes_no, self.window())
        try:
            return dialog.result_shortcut if dialog.exec() else None
        finally:
            dialog.deleteLater()
