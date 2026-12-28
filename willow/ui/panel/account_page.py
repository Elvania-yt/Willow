"""Page « Compte » (V4) : connexion par code, synchronisation, déconnexion, suppression.

La page ne fait qu'afficher AccountService et transmettre les clics. Elle n'existe
que si Willow connaît l'adresse du compte en ligne (état différent de OFF).
"""

from __future__ import annotations

from PySide6.QtCore import QDateTime, QLocale, Qt

from willow.core.i18n import Translator
from willow.ui import account as service
from willow.ui.fluent import FluentIcon, LineEdit, PushButton, SettingCard
from willow.ui.panel.cards import ButtonCard, SettingsPage

EMAIL, CODE, CONNECTED = "email", "code", "connected"
VIEWS = {service.SIGNED_OUT: EMAIL, service.SENDING: EMAIL,
         service.CODE_SENT: CODE, service.CHECKING: CODE,
         service.SIGNED_IN: CONNECTED, service.LEAVING: CONNECTED}


def wrapped(card: SettingCard) -> SettingCard:
    """Description sur deux lignes au besoin : un avertissement ne doit pas être coupé."""
    card.contentLabel.setWordWrap(True)
    card.contentLabel.show()
    card.vBoxLayout.setAlignment(card.contentLabel, Qt.AlignmentFlag(0))
    card.hBoxLayout.setStretchFactor(card.vBoxLayout, 100)
    # Place de deux lignes : le calcul automatique de Qt n'en prévoit qu'une ici.
    card.contentLabel.setAlignment(Qt.AlignmentFlag.AlignTop)
    card.contentLabel.setMinimumHeight(2 * card.contentLabel.fontMetrics().lineSpacing() + 2)
    card.setFixedHeight(80)
    return card


class InputCard(SettingCard):
    """Carte avec un champ et un bouton ; Entrée vaut un clic."""

    def __init__(self, icon, title: str, content: str, placeholder: str, button_text: str,
                 on_submit, max_length: int, parent=None):
        super().__init__(icon, title, content, parent)
        self.edit = LineEdit(self)
        self.edit.setPlaceholderText(placeholder)
        self.edit.setMaxLength(max_length)
        self.edit.setMinimumWidth(200)
        self.button = PushButton(button_text, self)
        self._on_submit = on_submit
        self.edit.returnPressed.connect(self._submit)
        self.button.clicked.connect(self._submit)
        self.hBoxLayout.addWidget(self.edit)
        self.hBoxLayout.addSpacing(8)
        self.hBoxLayout.addWidget(self.button)
        self.hBoxLayout.addSpacing(16)

    def _submit(self, *_args) -> None:
        text = self.edit.text().strip()
        if text and self.button.isEnabled():
            self._on_submit(text)

    def set_busy(self, busy: bool) -> None:
        self.edit.setEnabled(not busy)
        self.button.setEnabled(not busy)


class AccountPage(SettingsPage):
    def __init__(self, translator: Translator, account, parent=None):
        super().__init__("account", parent)
        self._tr, self._account = translator, account
        self.view_name = ""
        self._delete_warned = False
        self.group = self.add_group(translator.tr("panel.account"), [])
        self.add_group(translator.tr("panel.account.privacy"), [
            SettingCard(FluentIcon.INFO, translator.tr("panel.account.sent"),
                        translator.tr("panel.account.sent.desc")),
            SettingCard(FluentIcon.VPN, translator.tr("panel.account.kept"),
                        translator.tr("panel.account.kept.desc")),
        ])
        # Méthode liée : déconnectée d'office quand la page disparaît.
        account.changed.connect(self.refresh)
        self.refresh()

    # --- Affichage --------------------------------------------------------------

    def refresh(self) -> None:
        view = VIEWS.get(self._account.state, EMAIL)
        if view != self.view_name:
            self.view_name = view
            self._delete_warned = False
            cards = {EMAIL: self._email_cards, CODE: self._code_cards,
                     CONNECTED: self._connected_cards}[view]()
            self.group = self.replace_group(self.group, self._tr.tr("panel.account"),
                                            [wrapped(card) for card in cards])
        {EMAIL: self._refresh_email, CODE: self._refresh_code,
         CONNECTED: self._refresh_connected}[view]()

    def _error_or(self, text: str) -> str:
        return self._tr.tr(self._account.error_key) if self._account.error_key else text

    def _email_cards(self) -> list:
        tr = self._tr.tr
        self.email_card = InputCard(FluentIcon.MAIL, tr("panel.account.sign_in"), "",
                                    tr("panel.account.email"), tr("panel.account.send_code"),
                                    self._account.request_code, 254)
        return [self.email_card]

    def _refresh_email(self) -> None:
        busy = self._account.state == service.SENDING
        self.email_card.set_busy(busy)
        self.email_card.setContent(self._tr.tr("panel.account.sending") if busy else
                                   self._error_or(self._tr.tr("panel.account.sign_in.desc")))

    def _code_cards(self) -> list:
        tr = self._tr.tr
        self.code_card = InputCard(FluentIcon.MAIL, tr("panel.account.code"), "",
                                   "123456", tr("panel.account.verify"),
                                   self._account.verify_code, 12)
        self.back_card = ButtonCard(FluentIcon.RETURN, tr("panel.account.no_code"),
                                    tr("panel.account.no_code.desc"),
                                    tr("panel.account.back"), self._account.cancel_code)
        return [self.code_card, self.back_card]

    def _refresh_code(self) -> None:
        busy = self._account.state == service.CHECKING
        self.code_card.set_busy(busy)
        self.back_card.button.setEnabled(not busy)
        self.code_card.setContent(
            self._tr.tr("panel.account.checking") if busy else
            self._error_or(self._tr.tr("panel.account.code.desc", email=self._account.email)))
        if not busy:
            self.code_card.edit.setFocus()

    def _connected_cards(self) -> list:
        tr = self._tr.tr
        self.sync_card = ButtonCard(FluentIcon.SYNC, "", "", tr("panel.account.sync"),
                                    self._account.sync_now)
        self.sign_out_card = ButtonCard(FluentIcon.RETURN, tr("panel.account.sign_out"),
                                        tr("panel.account.sign_out.desc"),
                                        tr("panel.account.sign_out.button"),
                                        self._account.sign_out)
        self.delete_card = ButtonCard(FluentIcon.DELETE, tr("panel.account.delete"), "",
                                      "", self.delete_account)
        return [self.sync_card, self.sign_out_card, self.delete_card]

    def _refresh_connected(self) -> None:
        tr, account = self._tr.tr, self._account
        leaving = account.state == service.LEAVING
        self.sync_card.setTitle(tr("panel.account.signed_in", email=account.email))
        if leaving:
            text = tr("panel.account.leaving")
        elif account.syncing:
            text = tr("panel.account.syncing")
        else:
            text = self._error_or(self._last_sync_text())
        self.sync_card.setContent(text)
        self.sync_card.button.setEnabled(not leaving and not account.syncing)
        self.sign_out_card.button.setEnabled(not leaving)
        self.delete_card.button.setEnabled(not leaving)
        suffix = ".again" if self._delete_warned else ""
        self.delete_card.setContent(tr("panel.account.delete.desc" + suffix))
        self.delete_card.button.setText(tr("panel.account.delete.button" + suffix))

    def _last_sync_text(self) -> str:
        if not self._account.last_sync:
            return self._tr.tr("panel.account.never_synced")
        when = QDateTime.fromSecsSinceEpoch(int(self._account.last_sync))
        return self._tr.tr("panel.account.last_sync", when=QLocale(self._tr.language).toString(
            when, QLocale.FormatType.ShortFormat))

    # --- Actions ----------------------------------------------------------------

    def delete_account(self) -> None:
        """Premier clic : avertissement. Second clic : suppression."""
        if self._delete_warned:
            self._delete_warned = False
            self._account.delete_account()
        else:
            self._delete_warned = True
            self.refresh()

    def hideEvent(self, event) -> None:
        # Page quittée : l'avertissement ne reste pas armé.
        super().hideEvent(event)
        if self._delete_warned:
            self._delete_warned = False
            self.refresh()
