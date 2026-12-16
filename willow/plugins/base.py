"""Contrat des plugins de Willow.

Un plugin = un fichier dans willow/plugins/. Il déclare ses intentions (avec
leurs formulations FR et EN et l'indication « confirmation requise »), puis
exécute celle que le cerveau a reconnue. Il renvoie toujours une Response :
il n'affiche rien lui-même et ne touche jamais à Qt.

Formulations : texte libre, avec des paramètres entre accolades :
« ouvre {target} », « luminosité à {level} ». Accents, majuscules et
ponctuation n'ont pas d'importance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from willow.core.i18n import Translator
    from willow.core.settings import Settings


@dataclass(frozen=True)
class IntentSpec:
    name: str  # « plugin.action », unique
    phrases_fr: tuple[str, ...]
    phrases_en: tuple[str, ...]
    confirm: bool = False  # demander « Tu confirmes ? » avant d'exécuter
    confirm_key: str | None = None  # texte de la question de confirmation
    # Mots qui excluent l'intention (« éteins-toi » ≠ « éteins l'ordinateur »).
    forbidden_words: frozenset[str] = frozenset()
    # Si non vide : au moins un de ces mots doit être présent (« éteins le PC »
    # exige un mot qui désigne l'ordinateur ; « éteins » seul vise Willow).
    required_words: frozenset[str] = frozenset()

    @property
    def phrases(self) -> tuple[str, ...]:
        return self.phrases_fr + self.phrases_en


class ResponseKind(Enum):
    SILENT = "silent"  # action réussie : rien à afficher
    ANSWER = "answer"  # réponse à une question
    ERROR = "error"  # échec ou commande non comprise
    CONFIRM = "confirm"  # question oui/non
    CHOICES = "choices"  # liste de choix numérotés


@dataclass
class Choice:
    label: str
    action: Callable[[], Response]


@dataclass
class Response:
    kind: ResponseKind
    text: str = ""
    on_yes: Callable[[], Response] | None = None  # pour CONFIRM
    choices: list[Choice] = field(default_factory=list)  # pour CHOICES
    # Ordre pour l'application elle-même : quit, pause, resume, settings.
    app_command: str | None = None


def silent(app_command: str | None = None) -> Response:
    return Response(ResponseKind.SILENT, app_command=app_command)


def answer(text: str) -> Response:
    return Response(ResponseKind.ANSWER, text)


def error(text: str) -> Response:
    return Response(ResponseKind.ERROR, text)


def confirm(text: str, on_yes: Callable[[], Response]) -> Response:
    return Response(ResponseKind.CONFIRM, text, on_yes=on_yes)


def choices(text: str, options: list[Choice]) -> Response:
    return Response(ResponseKind.CHOICES, text, choices=options)


@dataclass
class OpenMatch:
    """Réponse d'un plugin à « ouvre X » : ce qu'il ouvrirait, et sa confiance."""

    label: str
    score: float  # 0 à 100
    action: Callable[[], Response]


@dataclass
class PluginContext:
    """Ce qu'un plugin a le droit d'utiliser."""

    settings: Settings
    translator: Translator
    plugins: list[Plugin] = field(default_factory=list)
    # Notification hors de la barre (minuteur, rappel). Fourni par l'application,
    # utilisable depuis n'importe quel thread.
    notifier: Callable[[str], None] | None = None

    def tr(self, key: str, **params) -> str:
        return self.translator.tr(key, **params)

    def notify(self, text: str) -> None:
        if self.notifier is not None:
            self.notifier(text)

    def plugin(self, plugin_id: str) -> Plugin | None:
        return next((p for p in self.plugins if p.id == plugin_id), None)


class Plugin:
    id: str = ""
    help_key: str | None = None  # ligne de « qu'est-ce que tu sais faire ? »
    intents: tuple[IntentSpec, ...] = ()

    def start(self, ctx: PluginContext) -> None:
        """Préparation en arrière-plan au démarrage (index…). Facultatif."""

    def stop(self) -> None:
        """Arrêt de Willow : libère threads et ressources. Facultatif."""

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        raise NotImplementedError

    def resolve_open(self, target: str, ctx: PluginContext) -> list[OpenMatch]:
        """Candidats pour « ouvre {target} ». Facultatif."""
        return []
