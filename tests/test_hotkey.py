import ctypes

import pytest

from tests.conftest import process_events_until
from willow.core.hotkey import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    WM_HOTKEY,
    GlobalHotkey,
    Hotkey,
    HotkeyError,
    RegisterResult,
    check_available,
)

# F24 n'existe sur presque aucun clavier : ces tests ne gênent pas l'utilisateur
# et ne risquent pas de tomber sur un raccourci déjà pris.
RARE = "ctrl+alt+shift+f24"
RARE_2 = "ctrl+alt+shift+f23"


@pytest.mark.parametrize(
    "text, canonical",
    [
        ("ctrl+alt+space", "ctrl+alt+space"),
        ("Alt+Ctrl+Space", "ctrl+alt+space"),
        ("ctrl + alt + espace", "ctrl+alt+space"),
        ("control+shift+W", "ctrl+shift+w"),
        ("win+alt+f5", "alt+win+f5"),
        ("ctrl+1", "ctrl+1"),
    ],
)
def test_parse_and_canonical_form(text, canonical):
    assert Hotkey.parse(text).to_string() == canonical


@pytest.mark.parametrize(
    "text",
    ["", "space", "shift+a", "ctrl+", "ctrl+ctrl+a", "hyper+a", "ctrl+alt+enter", "ctrl++a", "a+b"],
)
def test_invalid_hotkeys_are_refused(text):
    with pytest.raises(HotkeyError):
        Hotkey.parse(text)


def test_flags_and_virtual_key():
    hotkey = Hotkey.parse("ctrl+alt+space")
    assert hotkey.flags == MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
    assert hotkey.virtual_key == 0x20
    assert Hotkey.parse("ctrl+f1").virtual_key == 0x70
    assert Hotkey.parse("ctrl+a").virtual_key == 0x41


def test_display():
    hotkey = Hotkey.parse("shift+ctrl+space")
    assert hotkey.display("Espace", "Maj") == "Ctrl+Maj+Espace"
    assert Hotkey.parse("win+e").display() == "Win+E"


def test_known_windows_shortcuts():
    assert Hotkey.parse("win+e").is_known_windows_shortcut
    assert Hotkey.parse("alt+f4").is_known_windows_shortcut
    assert Hotkey.parse("win+space").is_known_windows_shortcut
    assert not Hotkey.parse("ctrl+alt+space").is_known_windows_shortcut  # le défaut de Willow


def test_register_and_receive(qapp):
    hotkey = GlobalHotkey()
    try:
        assert hotkey.register(Hotkey.parse(RARE)) is RegisterResult.OK
        pressed = []
        hotkey.pressed.connect(lambda: pressed.append(True))
        # On simule l'appui en postant le message que Windows enverrait.
        tid = ctypes.windll.kernel32.GetCurrentThreadId()
        ctypes.windll.user32.PostThreadMessageW(tid, WM_HOTKEY, hotkey.hotkey_id, 0)
        assert process_events_until(qapp, lambda: pressed)
    finally:
        hotkey.close()


def test_conflict_is_detected_and_previous_kept(qapp):
    owner, other = GlobalHotkey(), GlobalHotkey()
    try:
        assert owner.register(Hotkey.parse(RARE)) is RegisterResult.OK
        assert check_available(Hotkey.parse(RARE)) is RegisterResult.CONFLICT
        assert other.register(Hotkey.parse(RARE_2)) is RegisterResult.OK
        # Prendre le raccourci de « owner » échoue : « other » garde le sien.
        assert other.register(Hotkey.parse(RARE)) is RegisterResult.CONFLICT
        assert other.current == Hotkey.parse(RARE_2)
        assert check_available(Hotkey.parse(RARE_2)) is RegisterResult.CONFLICT
    finally:
        owner.close()
        other.close()


def test_unregister_frees_the_combination(qapp):
    hotkey = GlobalHotkey()
    hotkey.register(Hotkey.parse(RARE))
    hotkey.close()
    assert check_available(Hotkey.parse(RARE)) is RegisterResult.OK
