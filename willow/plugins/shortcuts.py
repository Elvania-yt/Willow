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
from willow.plugins.base import IntentSpec, Plugin, PluginContext, Response, answer, confirm, error

if TYPE_CHECKING:
    from willow.core.shortcut_check import ShortcutChecker
    from willow.core.shortcuts import Shortcut

# willow.core.shortcuts dépend du cerveau, qui dépend des plugins : on l'importe
# à l'usage pour ne pas créer d'import circulaire.

log = logging.getLogger("willow.plugins.shortcuts")

CREATE = "shortcuts.create_alias"

# Mots qui séparent la phrase de la commande, et qu'on retire (« fais », « then »).
_JOINERS = ("ça veut dire", "ca veut dire", "cela veut dire", "veut dire", "tu fais", "fais",
            "alors", "it means", "means", "you do", "then", "do")
_JOINER_WORDS = "|".join(re.escape(j) for j in _JOINERS)
_JOINER_INSIDE = re.compile(rf"\s+(?:{_JOINER_WORDS})\s+", re.IGNORECASE)
_JOINER_START = re.compile(rf"^(?:{_JOINER_WORDS})\s+", re.IGNORECASE)
_PUNCT_SPLIT = re.compile(r"\s*(?:,|:|;|→|->|=>)\s*")
_QUOTES = "«»\"'“”‘’ "


def split_alias(rest: str) -> tuple[str, str] | None:
    """« mode jeu, ouvre Steam » → (« mode jeu », « ouvre Steam »), ou None.

    D'abord la ponctuation (la transcription vocale met une virgule), sinon
    le premier mot de liaison (« fais », « alors », « then »…)."""
    rest = rest.strip().rstrip(".!?… ").strip()
    parts = _PUNCT_SPLIT.split(rest, maxsplit=1)
    if len(parts) != 2:
        parts = _JOINER_INSIDE.split(rest, maxsplit=1)
    if len(parts) != 2:
        return None
    phrase = parts[0].strip(_QUOTES)
    command = _JOINER_START.sub("", parts[1].strip()).strip(_QUOTES)
    if not phrase or not command:
        return None
    return phrase, command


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
    )

    def __init__(self):
        self._checker: ShortcutChecker | None = None

    def bind_dispatcher(self, dispatcher) -> None:
        from willow.core.shortcut_check import ShortcutChecker

        self._checker = ShortcutChecker(dispatcher)

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        if intent != CREATE or self._checker is None:
            return error(ctx.tr("error.plugin"))
        parts = split_alias(params.get("rest", ""))
        if parts is None:
            return answer(ctx.tr("shortcuts.create.howto"))
        phrase, command = parts
        problem = self._problem(phrase, command, ctx)
        if problem:
            return error(problem)
        builtin = self._checker.conflict(phrase)
        note = ctx.tr("shortcuts.create.conflict_note", phrase=phrase, builtin=builtin) if builtin else ""
        question = ctx.tr("shortcuts.create.confirm", phrase=phrase, command=command, note=note)
        return confirm(question, lambda: self._create(phrase, command, ctx))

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
