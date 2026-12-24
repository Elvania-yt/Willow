"""Pause de l'écoute permanente en plein écran."""

import pytest

from tests.conftest import process_events_until
from tests.test_app_voice import app, voice  # noqa: F401
from tests.test_voice_controller import FakeMic
from tests.test_wake_listener import awake  # noqa: F401
from willow.services import fullscreen
from willow.services.fullscreen import takes_whole_screen

real_is_fullscreen = fullscreen.is_fullscreen  # avant son remplacement par conftest
SCREEN = (0, 0, 2560, 1440)
LEFT = (-1920, 0, 0, 1080)


@pytest.mark.parametrize("window, screen, window_class, maximized, caption, expected", [
    (SCREEN, SCREEN, "UnrealWindow", False, False, True),  # jeu sans bordure
    (LEFT, LEFT, "Chrome_WidgetWin_1", True, False, True),  # vidéo, second écran
    ((-8, -8, 2568, 1448), SCREEN, "Notepad", True, True, False),  # agrandie, barre masquée
    ((0, 0, 2560, 1392), SCREEN, "Notepad", True, True, False),
    ((100, 100, 900, 700), SCREEN, "Notepad", False, True, False),
    (SCREEN, SCREEN, "WorkerW", False, False, False),  # le bureau
    (SCREEN, SCREEN, "XamlExplorerHostIslandWindow", False, False, False),  # Alt+Tab
])
def test_whole_screen(window, screen, window_class, maximized, caption, expected):
    assert takes_whole_screen(window, screen, window_class, maximized, caption) is expected


def test_never_raises(monkeypatch):
    def broken():
        raise OSError("fenêtre fermée")

    monkeypatch.setattr(fullscreen, "_exclusive", broken)
    assert real_is_fullscreen() is False


@pytest.fixture
def screen(monkeypatch):
    state = {"full": False}
    monkeypatch.setattr(fullscreen, "is_fullscreen", lambda: state["full"])
    return state


def test_mic_closes_in_fullscreen_and_reopens_after(awake, qapp, screen):
    screen["full"] = True
    awake._check_fullscreen()
    assert not awake.wake.running
    assert process_events_until(qapp, lambda: all(m.stopped for m in FakeMic.instances))
    screen["full"] = False
    awake._check_fullscreen()
    assert awake.wake.running


def test_hotkey_still_works_in_fullscreen(awake, qapp, screen):
    screen["full"] = True
    awake._check_fullscreen()
    awake._on_hotkey()
    assert awake.voice.is_listening
    awake._on_hotkey()
    assert not awake.wake.running  # toujours en plein écran


def test_pause_can_be_turned_off(awake, qapp, screen):
    screen["full"] = True
    awake._check_fullscreen()
    awake.settings.set("voice.pause_fullscreen", False)
    assert awake.wake.running and not awake.fullscreen_timer.isActive()
    awake.settings.set("voice.pause_fullscreen", True)
    assert not awake.wake.running


def test_mic_never_opens_if_already_fullscreen(app, qapp, voice, screen):
    voice.frames = None
    screen["full"] = True
    app.settings.set("general.first_run_done", True)
    app.settings.set("voice.wake", True)
    process_events_until(qapp, lambda: False, timeout_ms=100)
    assert FakeMic.instances == []


def test_screen_is_not_watched_without_permanent_listening(app, qapp):
    assert not app.fullscreen_timer.isActive()
