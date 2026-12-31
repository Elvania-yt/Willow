"""Configuration commune des tests : jamais de vraies données touchées."""

import logging
import os
import platform
import sys
import threading

import pytest

from willow.core.paths import ENV_OVERRIDE

# Les tests d'interface tournent sans afficher de fenêtre.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Sur un PC très chargé, Python lance « ver » pour lire la version de Windows, ce que
# never_launch_anything interdit. Lue ici une fois pour toutes, elle reste en mémoire.
platform.platform()


@pytest.fixture(scope="session")
def qapp():
    """Application Qt partagée par les tests d'interface."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def process_events_until(qapp, condition, timeout_ms: int = 2000) -> bool:
    """Fait tourner la boucle Qt jusqu'à ce que condition() soit vraie."""
    from PySide6.QtCore import QDeadlineTimer

    deadline = QDeadlineTimer(timeout_ms)
    while not condition():
        if deadline.hasExpired():
            return False
        qapp.processEvents()
    return True


@pytest.fixture(autouse=True)
def never_launch_anything(monkeypatch):
    """Aucun test ne doit ouvrir une vraie appli, un vrai site ou éteindre le PC."""

    def forbidden(*args, **kwargs):
        raise AssertionError(f"Lancement réel interdit pendant les tests : {args!r}")

    monkeypatch.setattr(os, "startfile", forbidden)
    import subprocess
    import webbrowser

    monkeypatch.setattr(webbrowser, "open", forbidden)
    monkeypatch.setattr(webbrowser, "open_new_tab", forbidden)
    from PySide6.QtGui import QDesktopServices

    monkeypatch.setattr(QDesktopServices, "openUrl", forbidden)
    real_popen = subprocess.Popen

    def guarded_popen(args, *a, **kw):
        # Les tests peuvent lancer Python (seconde instance de Willow), rien d'autre.
        program = str(args[0] if isinstance(args, (list, tuple)) else args).lower()
        if "python" not in program:
            forbidden(args)
        return real_popen(args, *a, **kw)

    monkeypatch.setattr(subprocess, "Popen", guarded_popen)

    # Volume, luminosité, touches multimédia, verrouillage, extinction : jamais en vrai.
    from willow.services import system_control

    for name in system_control.REAL_ACTIONS:
        monkeypatch.setattr(system_control, name, forbidden)

    # Raccourcis de jeux : jamais ceux du vrai bureau.
    from willow.services import app_index

    monkeypatch.setattr(app_index, "_desktop_dirs", lambda: [])

    # Fenêtres : ne jamais fermer (ni même lister) celles du PC.
    from willow.services import window_control

    for name in window_control.REAL_ACTIONS:
        monkeypatch.setattr(window_control, name, forbidden)
    monkeypatch.setattr(window_control, "list_windows", lambda include_minimized=True: [])

    # Boutons des autres applis : ni lus, ni activés.
    from willow.services import ui_automation

    for name in ui_automation.REAL_ACTIONS:
        monkeypatch.setattr(ui_automation, name, forbidden)

    # Plein écran : ne pas regarder le vrai écran (l'utilisateur peut être en jeu).
    from willow.services import fullscreen

    monkeypatch.setattr(fullscreen, "is_fullscreen", lambda: False)

    # Installation (V3) : jamais de vrai raccourci, registre, lancement ni effacement.
    from willow.core.install import System

    for name in ("create_shortcut", "write_uninstall_entry", "delete_uninstall_entry",
                 "launch", "delete_later"):
        monkeypatch.setattr(System, name, forbidden)

    # Mises à jour : jamais de vraie requête à GitHub.
    from willow.core import updates

    monkeypatch.setattr(updates, "_open", forbidden)
    monkeypatch.setattr(updates, "fetch_text", forbidden)

    # Pas de bip pendant les tests (l'utilisateur peut être en jeu).
    import winsound

    monkeypatch.setattr(winsound, "MessageBeep", lambda *a: None)

    # Pas de thread de rappels qui survive au test (et à son dossier temporaire).
    from willow.services.reminders import ReminderChecker

    monkeypatch.setattr(ReminderChecker, "start", lambda self: None)

    # Recherche de fichiers : jamais dans les vrais fichiers de l'utilisateur
    # (les tests qui en ont besoin injectent un faux index).
    from willow.services import file_search

    monkeypatch.setattr(file_search, "search_index", lambda query: [])

    # Démarrage avec Windows : jamais dans le vrai registre.
    from willow.core import autostart

    monkeypatch.setattr(autostart, "_read_registry", lambda: None)
    monkeypatch.setattr(autostart, "_write_registry", forbidden)
    monkeypatch.setattr(autostart, "_delete_registry", forbidden)

    # Voix : jamais le vrai micro, jamais les haut-parleurs, jamais Internet.
    # (Les tests utilisent des voix de synthèse, sans lecture.)
    import sounddevice
    import urllib.request

    for name in ("InputStream", "OutputStream", "Stream", "RawInputStream",
                 "RawOutputStream", "RawStream", "play", "rec", "playrec"):
        monkeypatch.setattr(sounddevice, name, forbidden)
    from willow.voice import audio, models, tts

    monkeypatch.setattr(audio, "list_microphones", lambda: [])
    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    monkeypatch.setattr(models, "_open", forbidden)
    from willow.core import cloud
    from willow.ui import account

    monkeypatch.setattr(cloud, "_open", forbidden)
    # Même une fois le vrai projet connu, les tests ne le connaissent pas.
    monkeypatch.setattr(account, "SUPABASE_URL", "")
    monkeypatch.setattr(tts.SapiSpeaker, "speak", forbidden)


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    """Chaque test travaille dans un dossier temporaire, pas dans %APPDATA%."""
    data = tmp_path / "WillowData"
    monkeypatch.setenv(ENV_OVERRIDE, str(data))
    return data


@pytest.fixture(autouse=True)
def restore_logging_and_hooks():
    """Retire les handlers et hooks posés par setup_logging après chaque test."""
    root = logging.getLogger()
    handlers_before = list(root.handlers)
    level_before = root.level
    excepthook, thread_excepthook = sys.excepthook, threading.excepthook
    yield
    for handler in list(root.handlers):
        if handler not in handlers_before:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level_before)
    sys.excepthook, threading.excepthook = excepthook, thread_excepthook
