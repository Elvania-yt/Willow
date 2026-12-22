from urllib.parse import unquote

import pytest
from PySide6.QtCore import Qt

from willow import __version__
from willow.core.hotkey import GlobalHotkey, Hotkey
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.report import report_mailto
from willow.core.settings import Settings
from willow.ui.panel.hotkey_dialog import HotkeyDialog, qt_to_hotkey_text
from willow.ui.panel.window import SettingsWindow

CTRL, ALT, SHIFT, META = (
    Qt.KeyboardModifier.ControlModifier,
    Qt.KeyboardModifier.AltModifier,
    Qt.KeyboardModifier.ShiftModifier,
    Qt.KeyboardModifier.MetaModifier,
)


@pytest.mark.parametrize(
    "key, modifiers, expected",
    [
        (Qt.Key.Key_Space, CTRL | ALT, "ctrl+alt+space"),
        (Qt.Key.Key_W, META | SHIFT, "shift+win+w"),
        (Qt.Key.Key_F5, CTRL, "ctrl+f5"),
        (Qt.Key.Key_7, ALT, "alt+7"),
        (Qt.Key.Key_Control, CTRL, None),  # modificateur seul : combinaison incomplète
        (Qt.Key.Key_Return, CTRL, None),  # touche non prise en charge
    ],
)
def test_qt_key_mapping(key, modifiers, expected):
    assert qt_to_hotkey_text(key.value, modifiers) == expected


@pytest.fixture
def settings():
    return Settings.load(settings_path())


@pytest.fixture
def panel(qapp, settings):
    window = SettingsWindow(settings, Translator("fr"), lambda: None)
    yield window
    window.close()
    window.deleteLater()


def test_panel_has_four_sections(panel):
    names = [p.objectName() for p in (panel.general_page, panel.personality_page,
                                      panel.intelligence_page, panel.help_page)]
    assert names == ["general", "personality", "intelligence", "help"]
    panel.show_page("help")
    assert panel.current_page_name() == "help"


def test_combos_write_settings(panel, settings):
    combo = panel.language_card.combo
    combo.setCurrentIndex(2)  # English
    assert settings.get("general.language") == "en"
    panel.tone_card.combo.setCurrentIndex(1)
    assert settings.get("personality.tone") == "butler"


def test_combos_show_current_values(qapp, settings):
    settings.set("general.language", "fr")
    settings.set("personality.tone", "casual")
    window = SettingsWindow(settings, Translator("fr"), lambda: None)
    try:
        assert window.language_card.combo.currentData() == "fr"
        assert window.tone_card.combo.currentData() == "casual"
        assert window.level_card.combo.currentData() == "basic"
    finally:
        window.deleteLater()


def test_hotkey_card_shows_readable_combo(panel):
    assert panel.hotkey_card.contentLabel.text() == "Ctrl+Alt+Espace"


def test_hotkey_dialog_checks(qapp):
    owner = GlobalHotkey()
    owner.register(Hotkey.parse("ctrl+alt+shift+f24"))
    dialog = HotkeyDialog(Translator("fr"), Hotkey.parse("ctrl+alt+space"))
    try:
        dialog.try_combination("shift+a")
        assert not dialog.save_button.isEnabled()
        assert "Ctrl, Alt ou Win" in dialog.message.text()

        dialog.try_combination("ctrl+alt+space")  # le raccourci actuel
        assert not dialog.save_button.isEnabled()

        dialog.try_combination("ctrl+alt+shift+f24")  # pris par une autre « appli »
        assert not dialog.save_button.isEnabled()
        assert "déjà utilisé" in dialog.message.text()

        dialog.try_combination("ctrl+alt+shift+f22")  # libre
        assert dialog.save_button.isEnabled()
        assert dialog.result_text == "ctrl+alt+shift+f22"

        dialog.try_combination("win+e")  # raccourci de Windows : accepté avec avertissement
        if dialog.save_button.isEnabled():
            assert "raccourci de Windows" in dialog.message.text()
    finally:
        owner.close()
        dialog.deleteLater()


def test_guide_opens_the_readme_in_the_browser(panel, monkeypatch):
    from PySide6.QtGui import QDesktopServices

    from willow.ui.panel import window as panel_window

    assert panel_window.guide_url("Elvania-yt/Willow") == "https://github.com/Elvania-yt/Willow#readme"
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    assert panel.guide_card.button.text() == "Ouvrir"
    panel.guide_card.button.click()
    assert opened == [panel_window.guide_url()]


def test_report_mailto_is_prefilled():
    url = report_mailto("Sujet é", "Décris le problème")
    assert url.startswith("mailto:")
    decoded = unquote(url)
    assert "subject=Sujet é" in decoded
    assert "Décris le problème" in decoded
    assert f"Willow {__version__}" in decoded
    assert "\n" not in url and " " not in url  # tout est encodé


def test_report_goes_to_the_creator():
    assert report_mailto("Sujet", "Texte").startswith("mailto:elvanya.yt%40gmail.com?")
