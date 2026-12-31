"""Attendre une autre appli et activer un de ses boutons.

Commun aux jeux (« Jouer » dans un launcher), aux routines et aux messages. Willow
n'agit que s'il trouve un seul bouton à ce nom exact, jamais au hasard.
"""

from __future__ import annotations

import time
from enum import Enum
from typing import Callable

from willow.services import ui_automation, window_control
from willow.services.app_index import app_text, clean_query, score_with_synonyms
from willow.services.window_control import AppWindow

POLL = 0.5  # secondes entre deux regards sur la fenêtre
MATCH_SCORE = 85.0


class Outcome(Enum):
    DONE = "done"
    STOPPED = "stopped"  # « laisse tomber »
    NO_WINDOW = "no_window"
    NOT_READY = "not_ready"  # fenêtre là, mais l'appli ne répond pas encore
    UNREADABLE = "unreadable"
    NO_BUTTON = "no_button"
    DISABLED = "disabled"
    SEVERAL = "several"


class AppControl:
    """pause(secondes) : attend, et renvoie True si l'utilisateur a tout annulé."""

    def __init__(self, windows=window_control, ui=ui_automation,
                 clock: Callable[[], float] = time.monotonic):
        self._windows = windows
        self._ui = ui
        self._clock = clock

    def find(self, app: str | None) -> AppWindow | None:
        """La fenêtre de cette appli, ou celle du dessus si aucun nom n'est donné."""
        if app is None:
            return next(iter(self._windows.list_windows(include_minimized=False)), None)
        wanted = clean_query(app)
        best, best_score = None, 0.0
        for window in self._windows.list_windows():
            score = max(score_with_synonyms(wanted, app_text(label)) for label in window.labels)
            if score > best_score:
                best, best_score = window, score
        return best if best_score >= MATCH_SCORE else None

    def wait_ready(self, app: str, timeout: float, pause: Callable[[float], bool]) -> Outcome:
        """Attend que l'appli ait une fenêtre stable et qui répond."""
        seen = None

        def look() -> Outcome:
            nonlocal seen
            window = self.find(app)
            if window is None:
                seen = None
                return Outcome.NO_WINDOW
            # Deux fois la même fenêtre : un écran de démarrage est vite remplacé.
            stable, seen = window.handle == seen, window.handle
            ready = stable and self._windows.is_responding(window.handle)
            return Outcome.DONE if ready else Outcome.NOT_READY

        return self._until_done(look, timeout, pause)

    def click(self, app: str | None, names: tuple[str, ...], timeout: float,
              pause: Callable[[float], bool]) -> Outcome:
        """Active le bouton qui porte un de ces noms, dès qu'il est là."""
        wanted = {app_text(name) for name in names}

        def look() -> Outcome:
            window = self.find(app)
            if window is None:
                return Outcome.NO_WINDOW
            try:
                found = [c for c in self._ui.controls(window.handle, *self._ui.CLICKABLE)
                         if c.invokable and app_text(c.name) in wanted]
                # Un vrai bouton passe avant un lien ou un menu du même nom.
                hits = [c for c in found if "button" in c.kind] or found
                if len(hits) != 1:
                    return Outcome.SEVERAL if hits else Outcome.NO_BUTTON
                if not hits[0].enabled:
                    return Outcome.DISABLED
                self._ui.invoke(hits[0])
            except OSError:
                return Outcome.UNREADABLE  # fenêtre en train de changer : on y revient
            return Outcome.DONE

        return self._until_done(look, timeout, pause)

    def _until_done(self, look: Callable[[], Outcome], timeout: float,
                    pause: Callable[[float], bool]) -> Outcome:
        deadline = self._clock() + timeout
        while True:
            outcome = look()
            if outcome is Outcome.DONE or self._clock() >= deadline:
                return outcome
            if pause(POLL):
                return Outcome.STOPPED
