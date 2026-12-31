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

import logging
import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Callable

from willow.core import forbidden

if TYPE_CHECKING:
    from willow.core.history import History
    from willow.core.i18n import Translator
    from willow.core.settings import Settings

log = logging.getLogger("willow.plugins")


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
    # Le paramètre qui termine la phrase est un texte à garder tel quel, article
    # compris (« rappelle-moi le garage »), et non un nom à chercher.
    free_text: bool = False
    # Phrase qui contient un texte personnel (rappel) : l'historique ne garde que
    # l'intention, jamais la phrase.
    private: bool = False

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
    key: str | None = None  # identifiant retenu par l'apprentissage (défaut : label)

    @property
    def learn_key(self) -> str:
        return self.key or self.label


@dataclass
class PluginContext:
    """Ce qu'un plugin a le droit d'utiliser."""

    settings: Settings
    translator: Translator
    plugins: list[Plugin] = field(default_factory=list)
    # Notification hors de la barre (minuteur, rappel). Fourni par l'application,
    # utilisable depuis n'importe quel thread.
    notifier: Callable[[str], None] | None = None
    # Historique et apprentissage (None : rien n'est noté ni appris).
    history: History | None = None
    # « Laisse tomber » pendant une attente : posé par le répartiteur.
    interrupt: threading.Event = field(default_factory=threading.Event)

    def tr(self, key: str, **params) -> str:
        return self.translator.tr(key, **params)

    def notify(self, text: str) -> None:
        if self.notifier is not None:
            self.notifier(text)

    def pause(self, seconds: float) -> bool:
        """Attend. Vrai si l'utilisateur a dit « laisse tomber » : il faut s'arrêter."""
        return self.interrupt.wait(seconds)

    # --- Dossiers interdits -----------------------------------------------------

    def forbidden_folders(self) -> list[str]:
        return list(self.settings.get(forbidden.SETTING) or [])

    def is_forbidden(self, path: str) -> bool:
        return forbidden.is_forbidden(path, self.forbidden_folders())

    # --- Apprentissage : une panne de la base ne casse jamais une commande ---------

    def _history_call(self, name: str, *args, default=None):
        if self.history is None:
            return default
        try:
            return getattr(self.history, name)(*args)
        except Exception:
            log.exception("Historique indisponible (%s)", name)
            return default

    def record_command(self, text: str, intent: str) -> None:
        self._history_call("record_command", text, intent)

    def record_use(self, kind: str, key: str) -> None:
        self._history_call("record_use", kind, key)

    def usage_boost(self, kind: str, key: str) -> float:
        return self._history_call("usage_boost", kind, key, default=0.0)

    def learn(self, kind: str, phrase: str, target: str) -> None:
        self._history_call("learn", kind, phrase, target)

    def learned(self, kind: str, phrase: str) -> str | None:
        return self._history_call("learned", kind, phrase)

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

    def bind_dispatcher(self, dispatcher) -> None:
        """Reçoit le répartiteur (raccourcis perso : comprendre une commande sans
        l'exécuter). Facultatif."""

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        raise NotImplementedError

    def resolve_open(self, target: str, ctx: PluginContext) -> list[OpenMatch]:
        """Candidats pour « ouvre {target} ». Facultatif."""
        return []
