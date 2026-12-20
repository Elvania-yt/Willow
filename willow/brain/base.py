"""Interface commune des cerveaux de Willow.

Le cerveau ne fait que comprendre : texte → intention + paramètres. Il
n'exécute rien. Une IA locale ou en ligne (V5) n'aura qu'à fournir un autre
Brain : les entrées, les plugins et les réponses ne changent pas.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

# Seuils de confiance (0 à 100).
ACCEPT_SCORE = 80  # au-dessus : on exécute
SUGGEST_SCORE = 60  # entre les deux : « tu voulais dire… ? »


@dataclass
class ParseResult:
    text: str
    intent: str | None = None
    params: dict[str, str] = field(default_factory=dict)
    score: float = 0.0
    suggestion: str | None = None  # phrase proposée quand rien n'est sûr
    matched: str | None = None  # phrase reconnue, réécrite proprement (« ouvre Steam »)

    @property
    def understood(self) -> bool:
        return self.intent is not None


class Brain(ABC):
    @abstractmethod
    def parse(self, text: str) -> ParseResult:
        """Traduit une commande en intention. Ne lève jamais d'exception."""
