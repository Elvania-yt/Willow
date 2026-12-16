"""Actions réelles sur le PC : touches multimédia, volume, luminosité,
verrouillage, extinction, redémarrage.

Tout ce qui agit vraiment sur la machine passe par ce module, pour qu'on
puisse le remplacer entièrement dans les tests (tests/conftest.py interdit
d'appeler ces fonctions : un test ne doit jamais couper le son ou éteindre le PC).
"""

from __future__ import annotations

import ctypes
import os
import subprocess

# Touches multimédia virtuelles de Windows (marchent avec Spotify, YouTube…).
MEDIA_KEYS = {
    "play_pause": 0xB3,
    "next": 0xB0,
    "previous": 0xB1,
    "stop": 0xB2,
}
KEYEVENTF_EXTENDEDKEY = 0x1
KEYEVENTF_KEYUP = 0x2


class BrightnessUnavailable(RuntimeError):
    """Aucun écran ne permet de régler la luminosité (écran externe sans DDC/CI…)."""


def press_media_key(name: str) -> None:
    vk = MEDIA_KEYS[name]
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, KEYEVENTF_EXTENDEDKEY, 0)
    user32.keybd_event(vk, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0)


# --- Volume (pycaw) --------------------------------------------------------------

def _endpoint():
    import comtypes
    from pycaw.pycaw import AudioUtilities

    comtypes.CoInitialize()  # sans effet si déjà fait dans ce thread
    return AudioUtilities.GetSpeakers().EndpointVolume


def get_volume() -> int:
    """Volume principal, de 0 à 100."""
    return round(_endpoint().GetMasterVolumeLevelScalar() * 100)


def set_volume(percent: int) -> None:
    endpoint = _endpoint()
    endpoint.SetMasterVolumeLevelScalar(max(0, min(100, percent)) / 100, None)
    if percent > 0:
        endpoint.SetMute(0, None)  # monter le son le rend audible


def is_muted() -> bool:
    return bool(_endpoint().GetMute())


def set_mute(muted: bool) -> None:
    _endpoint().SetMute(1 if muted else 0, None)


# --- Luminosité ------------------------------------------------------------------

def get_brightness() -> int:
    import screen_brightness_control as sbc

    try:
        values = sbc.get_brightness()
    except Exception as exc:
        raise BrightnessUnavailable(str(exc)) from exc
    if not values:
        raise BrightnessUnavailable("aucun écran réglable")
    return round(sum(values) / len(values))


def set_brightness(percent: int) -> None:
    """Règle tous les écrans qui le permettent."""
    import screen_brightness_control as sbc

    try:
        sbc.set_brightness(max(0, min(100, percent)))
    except Exception as exc:
        raise BrightnessUnavailable(str(exc)) from exc


# --- Session et alimentation -------------------------------------------------------

def lock_workstation() -> None:
    if not ctypes.windll.user32.LockWorkStation():
        raise OSError("LockWorkStation a échoué")


def _shutdown_exe(*args: str) -> None:
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "shutdown.exe")
    subprocess.run([exe, *args], check=True, creationflags=subprocess.CREATE_NO_WINDOW)


def shutdown_computer() -> None:
    _shutdown_exe("/s", "/t", "0")


def restart_computer() -> None:
    _shutdown_exe("/r", "/t", "0")


# Fonctions que les tests doivent remplacer (vérifié par tests/conftest.py).
REAL_ACTIONS = (
    "press_media_key", "set_volume", "set_mute", "set_brightness",
    "lock_workstation", "shutdown_computer", "restart_computer",
)
