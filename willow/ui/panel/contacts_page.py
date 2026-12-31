"""Page « Contacts » du panneau : à qui Willow peut envoyer un message."""

from __future__ import annotations

from typing import Callable

from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout

from willow.core import contacts
from willow.core.contacts import MAX_CONTACTS, MAX_NAME, Contact, clean_number, problems
from willow.core.i18n import Translator
from willow.core.settings import Settings
from willow.ui.fluent import (
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    LineEdit,
    PrimaryPushButton,
    PushButton,
    SettingCard,
    StrongBodyLabel,
)
from willow.ui.panel.cards import ButtonCard, SettingsPage


class ContactCard(SettingCard):
    def __init__(self, translator: Translator, contact: Contact, on_edit: Callable[[str], None],
                 on_delete: Callable[[str], None], parent=None):
        super().__init__(FluentIcon.PEOPLE, contact.name, contact.number, parent)
        self.edit_button = PushButton(translator.tr("panel.contacts.edit"), self)
        self.delete_button = PushButton(translator.tr("panel.contacts.delete"), self)
        self.edit_button.clicked.connect(lambda *_: on_edit(contact.id))
        self.delete_button.clicked.connect(lambda *_: on_delete(contact.id))
        for button in (self.edit_button, self.delete_button):
            self.hBoxLayout.addWidget(button)
            self.hBoxLayout.addSpacing(8)
        self.hBoxLayout.addSpacing(8)


class ContactDialog(QDialog):
    def __init__(self, translator: Translator, others: list[Contact],
                 contact: Contact | None = None, parent=None):
        super().__init__(parent)
        self._tr = translator
        self._others = others
        self._original = contact
        self.result_contact: Contact | None = None
        tr = translator.tr
        self.setWindowTitle(tr("contacts.editor.title_edit" if contact
                               else "contacts.editor.title_new"))
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(8)

        def field(key: str, value: str) -> LineEdit:
            edit = LineEdit(self)
            edit.setMaxLength(MAX_NAME)
            edit.setPlaceholderText(tr(f"contacts.editor.{key}.placeholder"))
            edit.setText(value)
            layout.addWidget(StrongBodyLabel(tr(f"contacts.editor.{key}"), self))
            layout.addWidget(edit)
            return edit

        self.name_edit = field("name", contact.name if contact else "")
        self.number_edit = field("number", contact.number if contact else "")
        self.title_edit = field("shown_as", contact.title if contact else "")
        explain = CaptionLabel(tr("contacts.editor.shown_as.explain"), self)
        explain.setWordWrap(True)
        layout.addWidget(explain)
        self.message = BodyLabel(self)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)

        self.save_button = PrimaryPushButton(tr("panel.save"), self)
        cancel = PushButton(tr("panel.cancel"), self)
        self.save_button.clicked.connect(self.try_save)
        cancel.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)

    def try_save(self, *_args) -> bool:
        ident = {"id": self._original.id} if self._original else {}
        contact = Contact(self.name_edit.text().strip(), clean_number(self.number_edit.text()),
                          self.title_edit.text().strip(), **ident)
        keys = problems(contact, self._others)
        if keys:
            self.message.setText("\n".join(self._tr.tr(key) for key in keys))
            return False
        self.result_contact = contact
        self.accept()
        return True


class ContactsPage(SettingsPage):
    def __init__(self, settings: Settings, translator: Translator,
                 ask_yes_no: Callable[[str, str], bool] | None = None,
                 editor: Callable[[Contact | None], Contact | None] | None = None, parent=None):
        super().__init__("contacts", parent)
        self._settings = settings
        self._tr = translator
        self._ask_yes_no = ask_yes_no or (lambda _title, _text: True)
        self._editor = editor or self._open_dialog
        tr = translator.tr
        self.add_card = ButtonCard(FluentIcon.ADD, tr("panel.contacts.add"),
                                   tr("panel.contacts.add.desc"),
                                   tr("panel.contacts.add.button"), self.add_contact)
        self.add_group(tr("panel.contacts"), [self.add_card])
        self.cards: list[ContactCard] = []
        self.list_group = self.add_group(tr("panel.contacts.list"), self._list_cards())

    def _list_cards(self) -> list:
        items = contacts.load(self._settings)
        self.add_card.button.setEnabled(len(items) < MAX_CONTACTS)
        self.cards = [ContactCard(self._tr, item, self.edit_contact, self.delete_contact)
                      for item in items]
        return self.cards or [SettingCard(FluentIcon.INFO, self._tr.tr("panel.contacts.none"))]

    def _save(self, items: list[Contact]) -> None:
        contacts.save(self._settings, items)
        self.list_group = self.replace_group(self.list_group, self._tr.tr("panel.contacts.list"),
                                             self._list_cards())

    def add_contact(self) -> None:
        created = self._editor(None)
        if created is not None:
            self._save(contacts.load(self._settings) + [created])

    def edit_contact(self, contact_id: str) -> None:
        items = contacts.load(self._settings)
        edited = self._editor(next(c for c in items if c.id == contact_id))
        if edited is not None:
            self._save([edited if c.id == contact_id else c for c in items])

    def delete_contact(self, contact_id: str) -> None:
        items = contacts.load(self._settings)
        target = next(c for c in items if c.id == contact_id)
        if self._ask_yes_no(self._tr.tr("panel.contacts.delete"),
                            self._tr.tr("panel.contacts.delete.confirm", name=target.name)):
            self._save([c for c in items if c.id != contact_id])

    def _open_dialog(self, contact: Contact | None) -> Contact | None:
        dialog = ContactDialog(self._tr, contacts.load(self._settings), contact, self.window())
        try:
            return dialog.result_contact if dialog.exec() else None
        finally:
            dialog.deleteLater()
