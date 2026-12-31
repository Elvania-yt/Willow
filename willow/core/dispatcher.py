"""Répartiteur : texte → cerveau → plugin → réponse.

C'est le seul endroit qui exécute les plugins. Il garantit que :
- un plugin qui plante ne fait jamais tomber Willow (erreur notée, message clair) ;
- une intention « confirmation requise » n'est exécutée qu'après un oui ;
- une commande non comprise est toujours signalée, avec une suggestion si possible.

Il retient aussi la question en cours (oui/non ou liste de choix). Elle
expire à la fermeture de la barre et au bout de PENDING_TTL secondes : un
« oui » tapé plus tard ne doit jamais éteindre le PC par surprise.

Il tourne hors du thread de l'interface et ne touche jamais à Qt.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, replace
from typing import Callable

from willow.brain.base import Brain, ParseResult
from willow.brain.basic import BasicBrain
from willow.brain.normalize import normalize_text
from willow.core import chain
from willow.core.choices import parse_choice
from willow.core.shortcuts import Shortcut, ShortcutBook, Step
from willow.plugins.base import (
    Choice,
    IntentSpec,
    Plugin,
    PluginContext,
    Response,
    ResponseKind,
    answer,
    confirm,
    error,
    silent,
)

log = logging.getLogger("willow.dispatcher")

PENDING_TTL = 120.0  # secondes

# Intentions de dialogue, déclarées par le plugin « Willow lui-même » mais
# traitées ici, car elles portent sur la question en cours.
YES, NO, CANCEL = "assistant.yes", "assistant.no", "assistant.cancel"

# Intentions interdites dans les étapes d'un raccourci : un raccourci ne crée ni
# ne supprime de raccourci (la question arrêterait la routine en plein milieu).
SHORTCUT_MANAGEMENT = frozenset({"shortcuts.create_alias", "shortcuts.delete"})


@dataclass
class _Pending:
    on_yes: Callable[[], Response] | None = None
    choices: list[Choice] | None = None
    created: float = 0.0


class Dispatcher:
    def __init__(self, plugins: list[Plugin], ctx: PluginContext, brain: Brain | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 shortcuts: ShortcutBook | None = None,
                 sleep: Callable[[float], bool | None] | None = None):
        self.ctx = ctx
        self.shortcuts = shortcuts
        self._sleep = sleep or ctx.pause
        ctx.plugins = plugins
        self._clock = clock
        self._pending: _Pending | None = None
        self._intents: dict[str, tuple[Plugin, IntentSpec]] = {}
        for plugin in plugins:
            for spec in plugin.intents:
                if spec.name in self._intents:
                    raise ValueError(f"Intention en double : {spec.name}")
                self._intents[spec.name] = (plugin, spec)
        self.brain = brain or BasicBrain([spec for _, spec in self._intents.values()])
        for plugin in plugins:
            plugin.bind_dispatcher(self)

    # --- Entrées ------------------------------------------------------------------

    def handle(self, text: str) -> Response:
        """Traite une commande tapée (ou dite, en V1.5)."""
        self.ctx.interrupt.clear()
        pending = self._current_pending()

        if pending is not None and pending.choices:
            labels = [c.label for c in pending.choices]
            index = parse_choice(text, labels)
            if index is not None:
                return self.answer_choice(index)

        result = self.brain.parse(text)
        shortcut, shortcut_result = self._match_shortcut(text)
        if shortcut is None and not result.understood:
            # Correction acceptée une fois (« Tu voulais dire… ? » + oui) : retenue.
            alias = self.ctx.learned("alias", text)
            if alias:
                result = self.brain.parse(alias)
                shortcut, shortcut_result = self._match_shortcut(alias)
        # Une phrase perso l'emporte sur une commande de Willow, sauf pendant un
        # dialogue (oui / non / laisse tomber restent ceux de Willow).
        if shortcut is not None and result.intent not in (YES, NO, CANCEL):
            self.clear_pending()
            self.ctx.record_command(text, "shortcuts.run")
            return self._remember(self.run_shortcut(shortcut))
        if not result.understood and (shortcut_result.score > result.score):
            result = shortcut_result  # meilleure suggestion : une phrase perso
        log.info("Commande comprise : %s (score %.0f)", result.intent, result.score)

        if result.intent == CANCEL:
            self.clear_pending()
            return silent()
        if result.intent in (YES, NO):
            if pending is None or pending.on_yes is None:
                return answer(self.ctx.tr("dialog.nothing_pending"))
            return self.answer_confirmation(result.intent == YES)

        # Toute autre commande abandonne la question en cours.
        self.clear_pending()
        commands = self.split_chain(text)
        if commands:
            private = any(spec.private for _, spec, _ in map(self.understand_step, commands))
            self.ctx.record_command("" if private else text, "chain.run")
            steps = tuple(Step(command=c) for c in commands)
            return self._remember(self.run_shortcut(Shortcut(text.strip(), (), steps)))
        if not result.understood:
            return self._remember(self._not_understood(text, result.suggestion))

        plugin, spec = self._intents[result.intent]
        self.ctx.record_command("" if spec.private else text, result.intent)
        if spec.confirm:
            question = self.ctx.tr(spec.confirm_key or "confirm.generic")
            return self._remember(confirm(question, lambda: self.run(plugin, spec, result.params)))
        return self._remember(self.run(plugin, spec, result.params))

    def answer_confirmation(self, yes: bool) -> Response:
        """Réponse à la question oui/non en cours (bouton ou texte)."""
        self.ctx.interrupt.clear()
        pending = self._current_pending()
        self.clear_pending()
        if pending is None or pending.on_yes is None:
            return answer(self.ctx.tr("dialog.expired")) if yes else silent()
        if not yes:
            return silent()
        return self._remember(self.safe_call(pending.on_yes, "confirmation"))

    def answer_choice(self, index: int) -> Response:
        """Choix d'une option de la liste en cours (bouton, numéro ou nom)."""
        self.ctx.interrupt.clear()
        pending = self._current_pending()
        self.clear_pending()
        if pending is None or not pending.choices:
            return answer(self.ctx.tr("dialog.expired"))
        if not 0 <= index < len(pending.choices):
            return error(self.ctx.tr("dialog.bad_choice", count=len(pending.choices)))
        return self._remember(self.safe_call(pending.choices[index].action, "choix"))

    def clear_pending(self) -> None:
        self._pending = None

    def is_cancel(self, text: str) -> bool:
        return self.brain.parse(text).intent == CANCEL

    def interrupt(self) -> None:
        """Arrête l'attente ou la routine en cours (appelable depuis un autre thread)."""
        self.ctx.interrupt.set()

    @property
    def intents(self) -> dict[str, IntentSpec]:
        """Toutes les intentions déclarées, par nom."""
        return {name: spec for name, (_, spec) in self._intents.items()}

    @property
    def has_pending(self) -> bool:
        return self._current_pending() is not None

    # --- Raccourcis perso (V2) ---------------------------------------------------

    def _match_shortcut(self, text: str):
        if self.shortcuts is None:
            return None, ParseResult(text)
        return self.shortcuts.match(text)

    def reserved_phrases(self) -> set[str]:
        """Phrases que les raccourcis ne peuvent pas prendre : oui, non, laisse tomber…"""
        return {normalize_text(p) for name in (YES, NO, CANCEL) if name in self._intents
                for p in self._intents[name][1].phrases}

    def understand_step(self, command: str) -> tuple[Plugin, IntentSpec, dict] | None:
        """Ce que ferait une étape (commande Willow), sans l'exécuter.

        Jamais un autre raccourci (pas de boucle), jamais oui / non."""
        result = self._parse_step(command)
        if result is None:
            return None
        plugin, spec = self._intents[result.intent]
        return plugin, spec, result.params

    def _parse_step(self, command: str) -> ParseResult | None:
        result = self.brain.parse(command)
        if (not result.understood or result.intent in (YES, NO, CANCEL)
                or result.intent in SHORTCUT_MANAGEMENT):
            return None
        return result

    def split_chain(self, text: str) -> list[str] | None:
        """« ouvre Steam puis Spotify » → les deux commandes. None s'il n'y en a qu'une."""
        return chain.split(text, self._parse_step)

    def _expand(self, shortcut: Shortcut) -> Shortcut:
        """Une étape « ouvre Steam puis Spotify » compte pour deux."""
        steps: list[Step] = []
        for step in shortcut.steps:
            commands = None if step.is_wait else self.split_chain(step.command)
            steps += [Step(command=c) for c in commands] if commands else [step]
        return replace(shortcut, steps=tuple(steps))

    def run_shortcut(self, shortcut: Shortcut) -> Response:
        """Lance un alias ou une routine. Les actions à confirmer le sont une seule
        fois, avant la première étape."""
        shortcut = self._expand(shortcut)
        log.info("Raccourci perso lancé (%d étape(s))", len(shortcut.steps))
        risky = []
        for command in shortcut.commands:
            understood = self.understand_step(command)
            if understood is not None and understood[1].confirm:
                risky.append((command, understood[1]))
        if not risky:
            return self._play(shortcut)
        if shortcut.is_routine:
            actions = ", ".join(f"« {command} »" for command, _ in risky)
            question = self.ctx.tr("shortcuts.confirm", name=shortcut.name, actions=actions)
        else:
            question = self.ctx.tr(risky[0][1].confirm_key or "confirm.generic")
        return confirm(question, lambda: self._play(shortcut))

    def _play(self, shortcut: Shortcut) -> Response:
        total = len(shortcut.steps)
        answers: list[str] = []
        app_command = None
        for number, step in enumerate(shortcut.steps, 1):
            if step.is_wait:
                if self._sleep(step.wait):
                    break
                continue
            understood = self.understand_step(step.command)
            if understood is None:
                key = ("shortcuts.step_not_understood" if shortcut.is_routine
                       else "shortcuts.alias_not_understood")
                log.warning("Raccourci perso : étape %d/%d incomprise", number, total)
                return error(self.ctx.tr(key, n=number, total=total, name=shortcut.name,
                                         command=step.command))
            response = self.run(*understood)  # déjà confirmé si besoin
            if self.ctx.interrupt.is_set():
                log.info("Raccourci perso annulé à l'étape %d/%d", number, total)
                return silent()
            if response.kind in (ResponseKind.SILENT, ResponseKind.ANSWER):
                if response.kind is ResponseKind.ANSWER and response.text:
                    answers.append(response.text)
                app_command = response.app_command or app_command
                continue
            # Erreur ou question (plusieurs fichiers…) : la routine s'arrête ici.
            log.info("Raccourci perso arrêté à l'étape %d/%d", number, total)
            if shortcut.is_routine:
                response.text = self.ctx.tr("shortcuts.step_stopped", n=number, total=total,
                                            name=shortcut.name, text=response.text)
            return response
        if answers:
            response = answer("\n".join(answers))
            response.app_command = app_command
            return response
        return silent(app_command)

    # --- Exécution --------------------------------------------------------------

    def run(self, plugin: Plugin, spec: IntentSpec, params: dict[str, str]) -> Response:
        """Exécute une intention en attrapant toute erreur du plugin."""
        return self.safe_call(lambda: plugin.execute(spec.name, params, self.ctx),
                              f"{plugin.id}/{spec.name}")

    def safe_call(self, action: Callable[[], Response], label: str = "action") -> Response:
        """Exécute une action en attrapant toute erreur."""
        try:
            response = action()
            if not isinstance(response, Response):
                raise TypeError(f"{label} a renvoyé {type(response).__name__}")
            return response
        except Exception:
            log.exception("Erreur pendant %s", label)
            return error(self.ctx.tr("error.plugin"))

    # --- Interne ----------------------------------------------------------------

    def _remember(self, response: Response) -> Response:
        """Retient la question posée par une réponse, pour la suite du dialogue."""
        if response.kind is ResponseKind.CONFIRM and response.on_yes is not None:
            self._pending = _Pending(on_yes=response.on_yes, created=self._clock())
        elif response.kind is ResponseKind.CHOICES and response.choices:
            self._pending = _Pending(choices=list(response.choices), created=self._clock())
        else:
            self._pending = None
        return response

    def _current_pending(self) -> _Pending | None:
        if self._pending is not None and self._clock() - self._pending.created > PENDING_TTL:
            log.info("Question en attente expirée")
            self._pending = None
        return self._pending

    def _accept_suggestion(self, text: str, suggestion: str) -> Response:
        intent = self.brain.parse(suggestion).intent
        if intent is None or not self.intents[intent].private:
            self.ctx.learn("alias", text, suggestion)
        return self.handle(suggestion)

    def _not_understood(self, text: str, suggestion: str | None) -> Response:
        message = self.ctx.tr("brain.not_understood", text=text.strip())
        if suggestion:
            question = f"{message} {self.ctx.tr('brain.did_you_mean', suggestion=suggestion)}"
            return confirm(question, lambda: self._accept_suggestion(text, suggestion))
        return error(message)
