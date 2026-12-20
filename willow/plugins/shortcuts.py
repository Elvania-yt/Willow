"""Raccourcis perso à la voix ou au clavier (V2) : « quand je dis X, fais Y ».

Crée un alias simple (une phrase, une commande), toujours après un « oui ».
Les routines de plusieurs étapes se font dans les réglages.

Rien n'est noté dans le journal à part des nombres : une phrase ou une
commande peut nommer un fichier perso.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from willow.brain.normalize import normalize_text
from rapidfuzz import fuzz

from willow.plugins.base import (
    Choice,
    IntentSpec,
    Plugin,
    PluginContext,
    Response,
    answer,
    choices,
    confirm,
    error,
)

if TYPE_CHECKING:
    from willow.core.shortcut_check import ShortcutChecker
    from willow.core.shortcuts import Shortcut

# willow.core.shortcuts dépend du cerveau, qui dépend des plugins : on l'importe
# à l'usage pour ne pas créer d'import circulaire.

log = logging.getLogger("willow.plugins.shortcuts")

CREATE = "shortcuts.create_alias"
LIST = "shortcuts.list"
DELETE = "shortcuts.delete"
HELP = "shortcuts.help"

MAX_LISTED = 10  # au-delà, « et N autres » : la liste est lue à voix haute
MIN_NAME_SCORE = 80  # « supprime le raccourci mode cinema » retrouve « Mode cinéma »

# Mots qui séparent la phrase de la commande, et qu'on retire (« fais », « then »).
_JOINERS = ("ça veut dire", "ca veut dire", "cela veut dire", "veut dire", "tu fais", "fais",
            "alors", "it means", "means", "you do", "then", "do")
_JOINER_WORDS = "|".join(re.escape(j) for j in _JOINERS)
_JOINER_INSIDE = re.compile(rf"\s+(?:{_JOINER_WORDS})\s+", re.IGNORECASE)
_JOINER_START = re.compile(rf"^(?:{_JOINER_WORDS})\s+", re.IGNORECASE)
# Coupures : virgule, deux-points, flèche… et un point suivi d'un espace (fin de
# phrase ajoutée par Whisper), jamais celui d'un nombre (« 1.5 »).
_PUNCT_SPLIT = re.compile(r"\s*(?:,|:|;|→|->|=>|(?<=\w)\.(?=\s))\s*")
_INNER_PUNCT = re.compile(r"\s*(?:[,;:]|\.(?=\s|$))\s*")
_QUOTES = "«»\"'“”‘’ "


def alias_candidates(rest: str) -> list[tuple[str, str]]:
    """Toutes les façons de couper « phrase, commande », dans l'ordre du texte.

    « mode jeu, ouvre Steam » → [(« mode jeu », « ouvre Steam »)]. La
    transcription vocale peut mettre une virgule ou un point au mauvais endroit
    (« music, time. Open Spotify ») : le plugin garde la coupure dont la
    commande est la mieux comprise. Ponctuation d'abord, puis mots de liaison
    (« fais », « alors », « then »…), qui sont retirés."""
    rest = rest.strip().rstrip(".!?… ").strip()
    found: list[tuple[str, str]] = []
    cuts = [*_PUNCT_SPLIT.finditer(rest), *_JOINER_INSIDE.finditer(rest)]
    for cut in cuts:
        phrase = _clean_phrase(rest[:cut.start()])
        command = _JOINER_START.sub("", rest[cut.end():].strip()).strip(_QUOTES)
        if phrase and command and (phrase, command) not in found:
            found.append((phrase, command))
    return found


def _clean_phrase(text: str) -> str:
    """La phrase sans la ponctuation ajoutée par la transcription (« music, time » → « music time »)."""
    return _INNER_PUNCT.sub(" ", text).strip().strip(_QUOTES).strip()


def split_alias(rest: str) -> tuple[str, str] | None:
    """La première coupure possible, ou None (sans cerveau sous la main)."""
    candidates = alias_candidates(rest)
    return candidates[0] if candidates else None


class ShortcutsPlugin(Plugin):
    id = "shortcuts"
    help_key = "help.shortcuts"
    intents = (
        IntentSpec(
            CREATE,
            ("quand je dis {rest}", "quand je te dis {rest}", "si je dis {rest}",
             "si je te dis {rest}", "crée un raccourci {rest}", "ajoute un raccourci {rest}"),
            ("when i say {rest}", "if i say {rest}", "whenever i say {rest}",
             "create a shortcut {rest}", "add a shortcut {rest}"),
        ),
        IntentSpec(
            LIST,
            ("mes raccourcis", "quels sont mes raccourcis", "liste mes raccourcis",
             "montre mes raccourcis", "donne-moi mes raccourcis", "c'est quoi mes raccourcis",
             "quels raccourcis j'ai"),
            ("my shortcuts", "what are my shortcuts", "list my shortcuts", "show my shortcuts",
             "which shortcuts do i have"),
        ),
        IntentSpec(
            DELETE,
            ("supprime le raccourci {name}", "supprime mon raccourci {name}",
             "efface le raccourci {name}", "efface mon raccourci {name}",
             "oublie le raccourci {name}", "retire le raccourci {name}",
             "supprime un raccourci", "efface un raccourci", "supprime le raccourci",
             "efface le raccourci"),
            ("delete the shortcut {name}", "delete my shortcut {name}",
             "remove the shortcut {name}", "remove my shortcut {name}",
             "forget the shortcut {name}", "delete a shortcut", "remove a shortcut",
             "delete the shortcut"),
        ),
        IntentSpec(
            HELP,
            ("comment marchent les raccourcis", "comment créer un raccourci",
             "aide sur les raccourcis", "aide raccourcis", "c'est quoi un raccourci",
             "comment faire un raccourci", "comment on fait un raccourci"),
            ("how do shortcuts work", "how do i create a shortcut", "help with shortcuts",
             "shortcuts help", "what is a shortcut"),
        ),
    )

    def __init__(self):
        self._checker: ShortcutChecker | None = None

    def bind_dispatcher(self, dispatcher) -> None:
        from willow.core.shortcut_check import ShortcutChecker

        self._checker = ShortcutChecker(dispatcher)

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        if intent == LIST:
            return self._list(ctx)
        if intent == DELETE:
            return self._ask_delete(params.get("name", ""), ctx)
        if intent == HELP:
            return answer(ctx.tr("shortcuts.help"))
        if intent != CREATE or self._checker is None:
            return error(ctx.tr("error.plugin"))
        candidates = alias_candidates(params.get("rest", ""))
        if not candidates:
            return answer(ctx.tr("shortcuts.create.howto"))
        phrase, command = self._best_cut(candidates)
        problem = self._problem(phrase, command, ctx)
        if problem:
            return error(problem)
        builtin = self._checker.conflict(phrase)
        note = ctx.tr("shortcuts.create.conflict_note", phrase=phrase, builtin=builtin) if builtin else ""
        question = ctx.tr("shortcuts.create.confirm", phrase=phrase, command=command, note=note)
        return confirm(question, lambda: self._create(phrase, command, ctx))

    def _best_cut(self, candidates: list[tuple[str, str]]) -> tuple[str, str]:
        """La coupure dont la commande est la mieux comprise (la première à égalité)."""
        best, best_score = candidates[0], -1.0
        for phrase, command in candidates:
            check = self._checker.step(command)
            score = check.score if check.ok else -1.0
            if score > best_score:
                best, best_score = (phrase, command), score
        return best

    def _problem(self, phrase: str, command: str, ctx: PluginContext) -> str | None:
        """Pourquoi ce raccourci ne peut pas être créé, ou None."""
        from willow.core import shortcuts as book

        items = book.load(ctx.settings)
        if len(items) >= book.MAX_SHORTCUTS:
            return ctx.tr("shortcuts.create.full", max=book.MAX_SHORTCUTS)
        shortcut = self._make(phrase, command)
        keys = book.problems(shortcut, items, self._checker.reserved())
        if "shortcuts.error.phrase_taken" in keys:
            owner = next(s for s in items
                         if any(normalize_text(p) == normalize_text(phrase)
                                for p in s.phrases))
            return ctx.tr("shortcuts.create.taken", phrase=phrase, name=owner.name)
        if not keys and self._checker.is_dialog_word(phrase):
            keys = ["shortcuts.error.phrase_reserved"]
        if keys:
            return ctx.tr("shortcuts.create.invalid", reason=ctx.tr(keys[0]))
        check = self._checker.step(command)
        if check.nested:
            return ctx.tr("shortcuts.create.nested", command=command)
        if check.managing:
            return ctx.tr("shortcuts.create.managing")
        if not check.ok:
            if check.suggestion:
                return ctx.tr("shortcuts.create.suggest", command=command,
                              suggestion=check.suggestion)
            return ctx.tr("shortcuts.create.not_understood", command=command)
        return None

    @staticmethod
    def _make(phrase: str, command: str) -> Shortcut:
        from willow.core.shortcuts import MAX_NAME, Shortcut, Step

        return Shortcut(phrase[:MAX_NAME].strip(), (phrase,), (Step(command=command),))

    def _create(self, phrase: str, command: str, ctx: PluginContext) -> Response:
        from willow.core import shortcuts as book

        # Revérifié : la liste a pu changer pendant la question (panneau ouvert).
        problem = self._problem(phrase, command, ctx)
        if problem:
            return error(problem)
        book.save(ctx.settings, book.load(ctx.settings) + [self._make(phrase, command)])
        log.info("Raccourci perso créé à la demande")
        return answer(ctx.tr("shortcuts.create.done", phrase=phrase))

    # --- Liste et suppression (V2 étape 6) ----------------------------------------

    @staticmethod
    def describe(shortcut, ctx: PluginContext) -> str:
        """« mode cinéma » → ouvre Netflix, ou « mode travail » → routine « Mode travail », 4 étapes."""
        phrase = shortcut.phrases[0]
        if shortcut.is_routine:
            return ctx.tr("shortcuts.list.routine", name=shortcut.name, phrase=phrase,
                          count=len(shortcut.steps))
        return ctx.tr("shortcuts.list.alias", name=shortcut.name, phrase=phrase,
                      command=shortcut.steps[0].command)

    def _list(self, ctx: PluginContext) -> Response:
        from willow.core import shortcuts as book

        items = book.load(ctx.settings)
        if not items:
            return answer(ctx.tr("shortcuts.list.none"))
        lines = [ctx.tr("shortcuts.list.intro", count=len(items))]
        lines += [f"• {self.describe(s, ctx)}" for s in items[:MAX_LISTED]]
        if len(items) > MAX_LISTED:
            lines.append(ctx.tr("shortcuts.list.more", count=len(items) - MAX_LISTED))
        return answer("\n".join(lines))

    @staticmethod
    def find(name: str, items: list) -> list:
        """Les raccourcis dont le nom ou une phrase ressemble le plus à « name »."""
        wanted = normalize_text(name.strip(_QUOTES))
        if not wanted:
            return []
        scored = []
        for shortcut in items:
            # Un bout de phrase compte aussi (« my game » → « start my game »),
            # un peu moins qu'une phrase entière ; la suppression est confirmée.
            score = max(max(fuzz.ratio(wanted, normalize_text(text)),
                            0.9 * fuzz.token_set_ratio(wanted, normalize_text(text)))
                        for text in (shortcut.name, *shortcut.phrases))
            if score >= MIN_NAME_SCORE:
                scored.append((score, shortcut))
        if not scored:
            return []
        best = max(score for score, _ in scored)
        return [s for score, s in scored if score == best]

    def _ask_delete(self, name: str, ctx: PluginContext) -> Response:
        from willow.core import shortcuts as book

        items = book.load(ctx.settings)
        if not name.strip(_QUOTES + ".!?"):
            if not items:
                return answer(ctx.tr("shortcuts.list.none"))
            return choices(ctx.tr("shortcuts.delete.which"),
                           [Choice(s.name, _DeleteChoice(self, s, ctx))
                            for s in items[:MAX_LISTED]])
        found = self.find(name, items)
        if not found:
            return error(ctx.tr("shortcuts.delete.unknown", name=name.strip(_QUOTES)))
        if len(found) == 1:
            return self._confirm_delete(found[0], ctx)
        return choices(ctx.tr("shortcuts.delete.which"),
                       [Choice(s.name, _DeleteChoice(self, s, ctx)) for s in found])

    # Les choix « lequel supprimer ? » portent le nom seul : on peut répondre
    # « mode travail » à la voix. La confirmation qui suit décrit le raccourci.

    def _confirm_delete(self, shortcut, ctx: PluginContext) -> Response:
        question = ctx.tr("shortcuts.delete.confirm", what=self.describe(shortcut, ctx))
        return confirm(question, lambda: self._delete(shortcut.id, ctx))

    @staticmethod
    def _delete(shortcut_id: str, ctx: PluginContext) -> Response:
        from willow.core import shortcuts as book

        items = book.load(ctx.settings)
        target = next((s for s in items if s.id == shortcut_id), None)
        if target is None:  # déjà supprimé entre-temps (panneau)
            return answer(ctx.tr("shortcuts.delete.gone"))
        book.save(ctx.settings, [s for s in items if s.id != shortcut_id])
        log.info("Raccourci perso supprimé à la demande")
        return answer(ctx.tr("shortcuts.delete.done", name=target.name))


class _DeleteChoice:
    """Choix « lequel supprimer ? » : mène à la confirmation."""

    def __init__(self, plugin: ShortcutsPlugin, shortcut, ctx: PluginContext):
        self._plugin, self._shortcut, self._ctx = plugin, shortcut, ctx

    def __call__(self) -> Response:
        return self._plugin._confirm_delete(self._shortcut, self._ctx)
