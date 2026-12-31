"""Fenêtres ouvertes : lesquelles, à quelle appli, et comment les fermer.

Fermer = la même demande que la croix de la fenêtre (WM_CLOSE) : l'appli peut
proposer d'enregistrer. Willow ne tue jamais un programme de force.

Les titres de fenêtres peuvent contenir un nom de document : ils ne sont
jamais journalisés.
"""

from __future__ import annotations

import ctypes
import logging
import ntpath
import os
from dataclasses import dataclass
from functools import lru_cache

log = logging.getLogger("willow.windows")

# Bureau, barre des tâches : jamais fermés.
SHELL_CLASSES = frozenset({"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"})
EXPLORER_CLASS = "CabinetWClass"
EXPLORER_NAMES = ("Explorateur de fichiers", "File Explorer")
# Programmes « hôtes » : leur nom ne dit pas quelle appli s'affiche.
HOSTS = frozenset({"applicationframehost", "java", "javaw", "python", "pythonw"})

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_DWMWA_CLOAKED = 14


@dataclass(frozen=True)
class AppWindow:
    handle: int
    app: str  # regroupe les fenêtres d'une même appli
    labels: tuple[str, ...]  # noms sous lesquels on peut la demander, le plus lisible d'abord

    @property
    def name(self) -> str:
        return self.labels[0]


def _process_path(pid: int) -> str:
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = ctypes.c_ulong(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        ok = kernel32.QueryFullProcessImageNameW(ctypes.c_void_p(handle), 0, buffer,
                                                 ctypes.byref(size))
        return buffer.value if ok else ""
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))


@lru_cache(maxsize=256)
def _description(path: str) -> str:
    """Nom lisible inscrit dans le programme (« Google Chrome »)."""
    import win32api

    try:
        language, codepage = win32api.GetFileVersionInfo(path, r"\VarFileInfo\Translation")[0]
        key = rf"\StringFileInfo\{language:04x}{codepage:04x}\FileDescription"
        return (win32api.GetFileVersionInfo(path, key) or "").strip()
    except Exception:  # programme sans fiche d'identité
        return ""


def window_labels(path: str, description: str, title: str, window_class: str) -> tuple[str, ...]:
    """Noms d'une fenêtre. Le titre ne sert que s'il ne peut pas être celui d'un
    document ou d'une page : « Discord - Bloc-notes » n'est pas Discord."""
    if window_class == EXPLORER_CLASS:
        return EXPLORER_NAMES
    stem = ntpath.splitext(ntpath.basename(path))[0]
    title = title.strip()
    labels = []
    if stem.lower() in HOSTS or not stem:
        labels.append(title)
    else:
        labels += [description, stem]
        if not any(mark in title for mark in (" - ", " – ", " — ", " | ")):
            labels.append(title)
    return tuple(dict.fromkeys(label for label in labels if label))


def _is_cloaked(handle: int) -> bool:
    """Fenêtre invisible mais déclarée visible (applis du Store en veille)."""
    value = ctypes.c_int(0)
    ctypes.windll.dwmapi.DwmGetWindowAttribute(
        ctypes.c_void_p(handle), _DWMWA_CLOAKED, ctypes.byref(value), ctypes.sizeof(value))
    return bool(value.value)


def list_windows(include_minimized: bool = True) -> list[AppWindow]:
    """Fenêtres d'applis ouvertes, celle du dessus d'abord. Jamais celles de Willow."""
    import win32con
    import win32gui
    import win32process

    found: list[AppWindow] = []

    def visit(handle, _):
        try:
            if not win32gui.IsWindowVisible(handle) or _is_cloaked(handle):
                return True
            if not include_minimized and win32gui.IsIconic(handle):
                return True
            window_class = win32gui.GetClassName(handle)
            title = win32gui.GetWindowText(handle)
            if window_class in SHELL_CLASSES or not title:
                return True
            if win32gui.GetWindowLong(handle, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOOLWINDOW:
                return True
            if win32gui.GetWindow(handle, win32con.GW_OWNER):
                return True  # boîte de dialogue : c'est sa fenêtre principale qui compte
            _, pid = win32process.GetWindowThreadProcessId(handle)
            if pid == os.getpid():
                return True
            path = _process_path(pid)
            labels = window_labels(path, _description(path) if path else "", title, window_class)
            if labels:
                stem = ntpath.splitext(ntpath.basename(path))[0].lower()
                app = labels[0] if stem in HOSTS or not path else path
                found.append(AppWindow(handle, app.lower(), labels))
        except Exception as exc:  # fenêtre fermée entre-temps
            log.debug("Fenêtre ignorée (%s)", type(exc).__name__)
        return True

    win32gui.EnumWindows(visit, None)
    return found


def is_responding(handle: int) -> bool:
    return not ctypes.windll.user32.IsHungAppWindow(ctypes.c_void_p(handle))


def close_window(handle: int) -> None:
    """Demande à une fenêtre de se fermer. OSError si Windows refuse (appli
    lancée en administrateur)."""
    import win32con
    import win32gui

    try:
        win32gui.PostMessage(handle, win32con.WM_CLOSE, 0, 0)
    except win32gui.error as exc:
        raise OSError(exc.winerror, "fermeture refusée") from None


# Fonctions que les tests doivent remplacer (voir tests/conftest.py).
REAL_ACTIONS = ("close_window",)
