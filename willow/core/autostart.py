"""Démarrage avec Windows.

Une valeur « Willow » dans HKCU\\...\\CurrentVersion\\Run (session de
l'utilisateur, sans droits administrateur). Elle lance Willow avec
--autostart ; Willow attend alors le délai réglé (30 s par défaut) avant de
s'afficher, pour ne pas ralentir l'ouverture de la session.

Une instance de test (WILLOW_DATA_DIR défini) ne touche jamais au registre.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from willow.core.paths import ENV_OVERRIDE

log = logging.getLogger("willow.autostart")

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "Willow"
FLAG = "--autostart"
MODES = ("delayed", "immediate", "never")
PROJECT_ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = PROJECT_ROOT / "Willow.pyw"


def launch_command() -> str:
    """Commande inscrite dans le registre."""
    from willow.core.install import Layout, bundle_dir

    bundle = bundle_dir()
    if bundle is not None:  # paquet V3 : jamais le chemin d'une version précise
        layout = Layout.default()
        pythonw = layout.pythonw if layout.contains(bundle) else bundle / "python" / "pythonw.exe"
        return f'"{pythonw}" -m willow {FLAG}'
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")  # sans fenêtre de console
    return f'"{pythonw if pythonw.exists() else python}" "{LAUNCHER}" {FLAG}'


# --- Registre (remplacé dans les tests) --------------------------------------------


def _read_registry() -> str | None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return str(value)
    except FileNotFoundError:
        return None


def _write_registry(command: str) -> None:
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)


def _delete_registry() -> None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE_NAME)
    except FileNotFoundError:
        pass


# --- Logique ----------------------------------------------------------------------


def is_test_instance() -> bool:
    return bool(os.environ.get(ENV_OVERRIDE))


def apply(mode: str) -> bool:
    """Met le registre en accord avec le réglage. Renvoie True si modifié."""
    if is_test_instance():
        return False
    current = _read_registry()
    if mode == "never":
        if current is None:
            return False
        _delete_registry()
        log.info("Démarrage avec Windows désactivé")
        return True
    wanted = launch_command()
    if current == wanted:
        return False
    _write_registry(wanted)
    log.info("Démarrage avec Windows activé (%s)", mode)
    return True


def remove() -> None:
    """Désinstallation : plus de démarrage avec Windows."""
    if not is_test_instance():
        _delete_registry()


def is_autostart(argv: list[str]) -> bool:
    return FLAG in argv


def startup_delay(argv: list[str], mode: str, delay: int) -> int | None:
    """Secondes à attendre avant de démarrer, ou None : ne pas démarrer du tout."""
    if not is_autostart(argv):
        return 0  # lancé à la main : tout de suite
    if mode == "never":
        return None  # ancienne entrée du registre : on ne démarre pas
    return max(0, int(delay)) if mode == "delayed" else 0
