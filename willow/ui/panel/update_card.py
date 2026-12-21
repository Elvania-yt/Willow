"""Carte « Mises à jour » de la page Aide (V3)."""

from __future__ import annotations

from willow.core.i18n import Translator
from willow.ui import updater as service
from willow.ui.fluent import FluentIcon, PushButton, SettingCard


class UpdateCard(SettingCard):
    """État des mises à jour, avec « Rechercher » ou « Installer »."""

    def __init__(self, translator: Translator, updater=None, parent=None):
        super().__init__(FluentIcon.SYNC, translator.tr("panel.updates"), None, parent)
        self._tr = translator
        self._updater = updater
        self.button = PushButton(self)
        self.button.clicked.connect(self._on_click)
        self.hBoxLayout.addWidget(self.button)
        self.hBoxLayout.addSpacing(16)
        if updater is not None:
            # Méthodes liées : déconnectées d'office quand la carte disparaît.
            updater.changed.connect(self.refresh)
            updater.progress.connect(self._on_progress)
        self.refresh()

    @property
    def state(self) -> str:
        return self._updater.state if self._updater is not None else service.DEV

    def refresh(self, *_args) -> None:
        tr, state = self._tr.tr, self.state
        current = self._updater.current if self._updater is not None else ""
        version = self._updater.info.version if self._updater is not None and self._updater.info else ""
        texts = {
            service.DEV: tr("panel.updates.dev"),
            service.NO_REPO: tr("panel.updates.no_repo"),
            service.IDLE: tr("panel.updates.idle", version=current),
            service.CHECKING: tr("panel.updates.checking"),
            service.UP_TO_DATE: tr("panel.updates.up_to_date", version=current),
            service.AVAILABLE: tr("panel.updates.available", version=version),
            service.DOWNLOADING: tr("panel.updates.downloading", percent=0),
            service.INSTALLING: tr("panel.updates.installing"),
            service.ERROR: tr(self._updater.error_key) if self._updater is not None
            and self._updater.error_key else "",
        }
        self.setContent(texts.get(state, ""))
        installing = state == service.AVAILABLE
        self.button.setText(tr("panel.updates.install" if installing else "panel.updates.check"))
        self.button.setEnabled(state in (service.IDLE, service.UP_TO_DATE, service.AVAILABLE,
                                         service.ERROR))

    def _on_progress(self, done: int, total: int) -> None:
        if self.state == service.DOWNLOADING:
            percent = int(done * 100 / total) if total else 0
            self.setContent(self._tr.tr("panel.updates.downloading", percent=percent))

    def _on_click(self) -> None:
        if self._updater is None:
            return
        if self.state == service.AVAILABLE:
            self._updater.install()
        else:
            self._updater.check_now()
