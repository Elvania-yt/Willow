"""Cartes de réglage réutilisables du panneau."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtWidgets import QVBoxLayout, QWidget

from willow.ui.fluent import (
    ComboBox,
    PushButton,
    ScrollArea,
    SettingCard,
    SettingCardGroup,
    SwitchButton,
)


class ComboCard(SettingCard):
    """Carte avec une liste déroulante. options : [(texte, valeur, activée)]."""

    def __init__(self, icon, title: str, content: str | None,
                 options: list[tuple[str, Any, bool]], current: Any,
                 on_change: Callable[[Any], None], parent=None):
        super().__init__(icon, title, content, parent)
        self.combo = ComboBox(self)
        for index, (label, value, enabled) in enumerate(options):
            self.combo.addItem(label, userData=value)
            if not enabled:
                self.combo.setItemEnabled(index, False)
        values = [value for _, value, _ in options]
        if current in values:
            self.combo.setCurrentIndex(values.index(current))
        self.combo.setMinimumWidth(200)
        self.combo.currentIndexChanged.connect(
            lambda index: on_change(self.combo.itemData(index))
        )
        self.hBoxLayout.addWidget(self.combo)
        self.hBoxLayout.addSpacing(16)


class ButtonCard(SettingCard):
    """Carte avec un bouton."""

    def __init__(self, icon, title: str, content: str | None, button_text: str,
                 on_click: Callable[[], None], parent=None):
        super().__init__(icon, title, content, parent)
        self.button = PushButton(button_text, self)
        self.button.clicked.connect(lambda *_: on_click())
        self.hBoxLayout.addWidget(self.button)
        self.hBoxLayout.addSpacing(16)


class SwitchCard(SettingCard):
    """Carte avec un interrupteur (textes « Activé » / « Désactivé »)."""

    def __init__(self, icon, title: str, content: str | None, checked: bool,
                 on_change: Callable[[bool], None], on_text: str, off_text: str, parent=None):
        super().__init__(icon, title, content, parent)
        self.switch = SwitchButton(parent=self)
        self.switch.setOnText(on_text)
        self.switch.setOffText(off_text)
        self.switch.setChecked(checked)
        self.switch.checkedChanged.connect(lambda value: on_change(bool(value)))
        self.hBoxLayout.addWidget(self.switch)
        self.hBoxLayout.addSpacing(16)


class SettingsPage(ScrollArea):
    """Page défilante qui empile des groupes de cartes."""

    def __init__(self, object_name: str, parent=None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.view = QWidget(self)
        self.view.setObjectName("view")
        self.layout_ = QVBoxLayout(self.view)
        self.layout_.setContentsMargins(36, 24, 36, 24)
        self.layout_.setSpacing(24)
        self.layout_.addStretch(1)
        self.setWidget(self.view)
        self.setWidgetResizable(True)
        self.setStyleSheet("QScrollArea, #view { background: transparent; border: none; }")

    def add_group(self, title: str, cards: list[QWidget]) -> SettingCardGroup:
        group = SettingCardGroup(title, self.view)
        for card in cards:
            group.addSettingCard(card)
        self.layout_.insertWidget(self.layout_.count() - 1, group)
        return group

    def replace_group(self, old: QWidget, title: str, cards: list[QWidget]) -> SettingCardGroup:
        """Reconstruit un groupe à la même place (liste qui change)."""
        index = self.layout_.indexOf(old)
        self.layout_.removeWidget(old)
        old.hide()  # sinon visible, hors de sa place, jusqu'à sa suppression
        old.deleteLater()
        group = SettingCardGroup(title, self.view)
        for card in cards:
            group.addSettingCard(card)
        self.layout_.insertWidget(index, group)
        return group
