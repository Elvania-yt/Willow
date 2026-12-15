from PySide6.QtWidgets import QSystemTrayIcon

from willow.core.i18n import Translator
from willow.core.state import StateController, WillowState
from willow.ui.icons import app_icon
from willow.ui.tray import TrayIcon


def test_state_toggle_and_signal():
    state = StateController()
    seen = []
    state.changed.connect(seen.append)
    state.toggle()
    state.pause()  # déjà en pause : pas de second signal
    state.resume()
    assert seen == [WillowState.PAUSED, WillowState.ACTIVE]


def test_icons_are_drawn(qapp):
    for paused in (False, True):
        icon = app_icon(paused)
        assert not icon.isNull()
        assert not icon.pixmap(32, 32).isNull()


def test_left_click_toggles_pause(qapp):
    state = StateController()
    tray = TrayIcon(Translator("fr"), state)
    tray._on_activated(QSystemTrayIcon.ActivationReason.Trigger)
    assert state.is_paused
    tray._on_activated(QSystemTrayIcon.ActivationReason.Context)  # clic droit : menu seulement
    assert state.is_paused
    tray._on_activated(QSystemTrayIcon.ActivationReason.Trigger)
    assert not state.is_paused


def test_menu_and_tooltip_follow_state(qapp):
    state = StateController()
    tray = TrayIcon(Translator("fr"), state)
    assert tray.pause_action.text() == "Mettre en pause"
    assert tray.icon.toolTip() == "Willow"
    state.pause()
    assert tray.pause_action.text() == "Reprendre"
    assert tray.icon.toolTip() == "Willow (en pause)"


def test_menu_actions_emit_signals(qapp):
    state = StateController()
    tray = TrayIcon(Translator("en"), state)
    quits = []
    tray.quit_requested.connect(lambda: quits.append(True))
    tray.quit_action.trigger()
    tray.pause_action.trigger()
    assert quits == [True]
    assert state.is_paused
    assert tray.quit_action.text() == "Quit Willow"
