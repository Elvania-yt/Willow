"""États de Willow.

- Actif : écoute selon le mode choisi (voix en V1.5), barre de texte disponible.
- En pause : le micro est coupé (V1.5), la barre de texte reste utilisable.
- Éteint : n'est pas un état, le programme se ferme.
"""

from enum import Enum

from PySide6.QtCore import QObject, Signal


class WillowState(Enum):
    ACTIVE = "active"
    PAUSED = "paused"


class StateController(QObject):
    """Garde l'état courant et prévient quand il change."""

    changed = Signal(object)  # WillowState

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._state = WillowState.ACTIVE

    @property
    def state(self) -> WillowState:
        return self._state

    @property
    def is_paused(self) -> bool:
        return self._state is WillowState.PAUSED

    def pause(self) -> None:
        self._set(WillowState.PAUSED)

    def resume(self) -> None:
        self._set(WillowState.ACTIVE)

    def toggle(self) -> None:
        self._set(WillowState.ACTIVE if self.is_paused else WillowState.PAUSED)

    def _set(self, state: WillowState) -> None:
        if state is not self._state:
            self._state = state
            self.changed.emit(state)
