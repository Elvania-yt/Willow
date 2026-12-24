"""Une appli occupe-t-elle tout l'écran (jeu, film, présentation) ?

L'écoute permanente se met alors en pause : le processeur reste au jeu, et les
voix du film ou des coéquipiers ne sont pas écoutées. Seule la fenêtre au
premier plan compte : revenir au bureau (Alt+Tab) relance l'écoute.

Ni le titre ni le nom de l'appli ne sont lus.
"""

from __future__ import annotations

import ctypes
import logging
import os

from willow.services.window_control import SHELL_CLASSES

log = logging.getLogger("willow.windows")

# Le bureau, et les écrans de Windows posés par-dessus tout (Alt+Tab, vue des tâches).
IGNORED_CLASSES = SHELL_CLASSES | {"XamlExplorerHostIslandWindow", "MultitaskingViewFrame",
                                   "ForegroundStaging"}
# SHQueryUserNotificationState : jeu en plein écran exclusif, mode présentation.
_EXCLUSIVE_STATES = {3, 4}

Rect = tuple[int, int, int, int]  # gauche, haut, droite, bas


def covers(window: Rect, screen: Rect) -> bool:
    return (window[0] <= screen[0] and window[1] <= screen[1]
            and window[2] >= screen[2] and window[3] >= screen[3])


def takes_whole_screen(window: Rect, screen: Rect, window_class: str,
                       maximized: bool, has_caption: bool) -> bool:
    """Une fenêtre agrandie couvre aussi tout l'écran quand la barre des tâches se
    masque toute seule : elle garde sa barre de titre, un vrai plein écran non."""
    if window_class in IGNORED_CLASSES or (maximized and has_caption):
        return False
    return covers(window, screen)


def _exclusive() -> bool:
    state = ctypes.c_int(0)
    failed = ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
    return not failed and state.value in _EXCLUSIVE_STATES


def _foreground_is_fullscreen() -> bool:
    import win32api
    import win32con
    import win32gui
    import win32process

    handle = win32gui.GetForegroundWindow()
    if not handle or win32process.GetWindowThreadProcessId(handle)[1] == os.getpid():
        return False
    monitor = win32api.MonitorFromWindow(handle, win32con.MONITOR_DEFAULTTONEAREST)
    style = win32gui.GetWindowLong(handle, win32con.GWL_STYLE)
    return takes_whole_screen(
        win32gui.GetWindowRect(handle), win32api.GetMonitorInfo(monitor)["Monitor"],
        win32gui.GetClassName(handle),
        maximized=win32gui.GetWindowPlacement(handle)[1] == win32con.SW_SHOWMAXIMIZED,
        has_caption=style & win32con.WS_CAPTION == win32con.WS_CAPTION)


def is_fullscreen() -> bool:
    """Ne lève jamais d'erreur (fenêtre fermée entre-temps…) : dans le doute, non."""
    try:
        return _exclusive() or _foreground_is_fullscreen()
    except Exception as exc:
        log.debug("Plein écran indéterminé (%s)", type(exc).__name__)
        return False
