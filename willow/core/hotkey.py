"""Raccourci clavier global (API Windows RegisterHotKey).

RegisterHotKey ne surveille que la combinaison choisie (contrairement à un
crochet clavier, qui voit toutes les touches et inquiète les antivirus) et
refuse une combinaison déjà prise par une autre appli : c'est ainsi qu'on
détecte les conflits. On prévient aussi pour les raccourcis connus de Windows,
que RegisterHotKey ne refuse pas toujours.

Format texte d'un raccourci : « ctrl+alt+space » (minuscules, ordre libre).
"""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from dataclasses import dataclass
from enum import Enum

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

log = logging.getLogger("willow.hotkey")

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY = 0x0312
ERROR_HOTKEY_ALREADY_REGISTERED = 1409

MODIFIER_ORDER = ("ctrl", "alt", "shift", "win")
MODIFIER_FLAGS = {"ctrl": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN}
MODIFIER_ALIASES = {"control": "ctrl", "ctl": "ctrl", "windows": "win", "meta": "win", "super": "win"}

KEY_CODES: dict[str, int] = {"space": 0x20}
KEY_CODES.update({chr(c).lower(): c for c in range(ord("A"), ord("Z") + 1)})
KEY_CODES.update({str(d): 0x30 + d for d in range(10)})
KEY_CODES.update({f"f{n}": 0x6F + n for n in range(1, 25)})
KEY_ALIASES = {"espace": "space", "spacebar": "space"}

# Raccourcis de Windows (et universels) qu'il vaut mieux ne pas prendre.
KNOWN_WINDOWS_SHORTCUTS = frozenset(
    {
        "alt+f4", "alt+space", "alt+tab", "ctrl+a", "ctrl+c", "ctrl+f", "ctrl+n", "ctrl+o", "ctrl+p", "ctrl+s", "ctrl+t",
        "ctrl+v", "ctrl+w", "ctrl+x", "ctrl+y", "ctrl+z", "ctrl+shift+t", "ctrl+shift+n",
        "win+a", "win+b", "win+d", "win+e", "win+g", "win+h", "win+i", "win+k", "win+l",
        "win+m", "win+n", "win+p", "win+r", "win+s", "win+t", "win+u", "win+v", "win+w",
        "win+x", "win+z", "win+space", "win+shift+s", "win+ctrl+d", "win+ctrl+f4",
        "win+alt+r", "win+alt+g", "win+alt+b", "win+1", "win+2", "win+3", "win+4", "win+5",
        "win+6", "win+7", "win+8", "win+9", "win+0", "win+shift+m", "win+ctrl+enter",
        "ctrl+shift+esc", "ctrl+alt+del",
    }
)


class HotkeyError(ValueError):
    """Texte de raccourci invalide."""


@dataclass(frozen=True)
class Hotkey:
    modifiers: frozenset[str]
    key: str

    @classmethod
    def parse(cls, text: str) -> Hotkey:
        parts = [p.strip().lower() for p in text.replace(" ", "").split("+")]
        if not parts or any(not p for p in parts):
            raise HotkeyError(f"Raccourci invalide : {text!r}")
        *mods, key = parts
        mods = [MODIFIER_ALIASES.get(m, m) for m in mods]
        key = KEY_ALIASES.get(key, key)
        if any(m not in MODIFIER_FLAGS for m in mods) or len(set(mods)) != len(mods):
            raise HotkeyError(f"Modificateur inconnu ou répété : {text!r}")
        if key not in KEY_CODES:
            raise HotkeyError(f"Touche non prise en charge : {text!r}")
        hotkey = cls(frozenset(mods), key)
        # Il faut Ctrl, Alt ou Win : sinon le raccourci volerait une touche
        # qu'on tape normalement (Maj+A = « A » majuscule).
        if not hotkey.modifiers & {"ctrl", "alt", "win"}:
            raise HotkeyError(f"Il faut Ctrl, Alt ou Win dans le raccourci : {text!r}")
        return hotkey

    def to_string(self) -> str:
        mods = [m for m in MODIFIER_ORDER if m in self.modifiers]
        return "+".join([*mods, self.key])

    def display(self, space: str = "Space", shift: str = "Shift") -> str:
        """Texte lisible : « Ctrl+Alt+Espace ». Les noms traduits sont fournis par l'appelant."""
        names = {"ctrl": "Ctrl", "alt": "Alt", "shift": shift, "win": "Win"}
        mods = [names[m] for m in MODIFIER_ORDER if m in self.modifiers]
        key = space if self.key == "space" else self.key.upper()
        return "+".join([*mods, key])

    @property
    def flags(self) -> int:
        value = MOD_NOREPEAT  # garder la touche enfoncée ne répète pas l'action
        for mod in self.modifiers:
            value |= MODIFIER_FLAGS[mod]
        return value

    @property
    def virtual_key(self) -> int:
        return KEY_CODES[self.key]

    @property
    def is_known_windows_shortcut(self) -> bool:
        return self.to_string() in KNOWN_WINDOWS_SHORTCUTS


class RegisterResult(Enum):
    OK = "ok"
    CONFLICT = "conflict"  # déjà pris par une autre appli
    FAILED = "failed"


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
_user32.RegisterHotKey.restype = wintypes.BOOL
_user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
_user32.UnregisterHotKey.restype = wintypes.BOOL


def _register(hotkey_id: int, hotkey: Hotkey) -> RegisterResult:
    if _user32.RegisterHotKey(None, hotkey_id, hotkey.flags, hotkey.virtual_key):
        return RegisterResult.OK
    error = ctypes.get_last_error()
    if error == ERROR_HOTKEY_ALREADY_REGISTERED:
        return RegisterResult.CONFLICT
    log.error("RegisterHotKey a échoué (code %s) pour %s", error, hotkey.to_string())
    return RegisterResult.FAILED


class _HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, owner: GlobalHotkey):
        super().__init__()
        self._owner = owner

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == self._owner.hotkey_id:
                self._owner.pressed.emit()
                return True, 0
        return False, 0


class GlobalHotkey(QObject):
    """Un raccourci global. Doit vivre dans le thread principal de Qt."""

    pressed = Signal()
    _next_id = 0x5157  # identifiant propre au processus

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        GlobalHotkey._next_id += 1
        self.hotkey_id = GlobalHotkey._next_id
        self.current: Hotkey | None = None
        self._filter = _HotkeyFilter(self)
        QCoreApplication.instance().installNativeEventFilter(self._filter)

    def register(self, hotkey: Hotkey) -> RegisterResult:
        """Remplace le raccourci actuel. En cas d'échec, l'ancien est remis."""
        previous = self.current
        self.unregister()
        result = _register(self.hotkey_id, hotkey)
        if result is RegisterResult.OK:
            self.current = hotkey
            log.info("Raccourci enregistré : %s", hotkey.to_string())
        else:
            log.warning("Raccourci %s refusé (%s)", hotkey.to_string(), result.value)
            if previous is not None and _register(self.hotkey_id, previous) is RegisterResult.OK:
                self.current = previous
        return result

    def unregister(self) -> None:
        if self.current is not None:
            _user32.UnregisterHotKey(None, self.hotkey_id)
            self.current = None

    def close(self) -> None:
        self.unregister()
        app = QCoreApplication.instance()
        if app is not None:
            app.removeNativeEventFilter(self._filter)


def check_available(hotkey: Hotkey) -> RegisterResult:
    """Teste si un raccourci est libre (l'enregistre puis le libère aussitôt)."""
    probe_id = 0x7FFF
    result = _register(probe_id, hotkey)
    if result is RegisterResult.OK:
        _user32.UnregisterHotKey(None, probe_id)
    return result
