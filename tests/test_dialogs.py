"""Dialogues : oui/non, choix, suggestion, annulation, expiration."""

import pytest

from willow.core.choices import parse_choice
from willow.core.dispatcher import PENDING_TTL, Dispatcher
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.plugins.assistant import AssistantPlugin
from willow.plugins.base import (
    Choice,
    IntentSpec,
    Plugin,
    PluginContext,
    ResponseKind,
    choices,
    silent,
)

LABELS = ["Word", "WordPad", "Wordle"]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("2", 1), ("le 2", 1), ("numéro 3", 2), ("le deuxième", 1), ("la première", 0),
        ("the second one", 1), ("third", 2), ("le dernier", 2), ("last", 2), ("1er", 0),
        ("ouvre le 2", 1), ("Word", 0), ("wordpad", 1), ("worpad", 1),
        ("4", None), ("0", None), ("le cinquième", None), ("spotify", None), ("", None),
    ],
)
def test_parse_choice(text, expected):
    assert parse_choice(text, LABELS) == expected


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class DangerPlugin(Plugin):
    id = "danger"
    intents = (
        IntentSpec("danger.boom", ("éteins l'ordinateur",), ("shut down the computer",),
                   confirm=True),
        IntentSpec("danger.pick", ("ouvre word",), ("open word",)),
        IntentSpec("danger.other", ("fais autre chose",), ("do something else",)),
    )

    def __init__(self):
        self.done = []

    def execute(self, intent, params, ctx):
        if intent == "danger.pick":
            return choices("Lequel ?", [
                Choice(label, lambda label=label: self._open(label)) for label in LABELS
            ])
        self.done.append(intent)
        return silent()

    def _open(self, label):
        self.done.append(label)
        return silent()


@pytest.fixture
def env():
    clock = FakeClock()
    ctx = PluginContext(Settings.load(settings_path()), Translator("fr"))
    plugin = DangerPlugin()
    return Dispatcher([AssistantPlugin(), plugin], ctx, clock=clock), plugin, clock


def test_typed_yes_confirms(env):
    dispatcher, plugin, _ = env
    assert dispatcher.handle("éteins l'ordinateur").kind is ResponseKind.CONFIRM
    assert dispatcher.handle("oui").kind is ResponseKind.SILENT
    assert plugin.done == ["danger.boom"]
    assert not dispatcher.has_pending


def test_typed_no_cancels(env):
    dispatcher, plugin, _ = env
    dispatcher.handle("éteins l'ordinateur")
    assert dispatcher.handle("non").kind is ResponseKind.SILENT
    assert plugin.done == []
    # Un « oui » après coup ne fait plus rien.
    assert dispatcher.handle("oui").kind is ResponseKind.ANSWER
    assert plugin.done == []


def test_button_answers(env):
    dispatcher, plugin, _ = env
    dispatcher.handle("shut down the computer")
    dispatcher.answer_confirmation(True)
    assert plugin.done == ["danger.boom"]
    dispatcher.answer_confirmation(True)  # second clic : rien de plus
    assert plugin.done == ["danger.boom"]


@pytest.mark.parametrize("cancel", ["laisse tomber", "Willow, laisse tomber", "never mind", "annule"])
def test_cancel_drops_question(env, cancel):
    dispatcher, plugin, _ = env
    dispatcher.handle("éteins l'ordinateur")
    assert dispatcher.handle(cancel).kind is ResponseKind.SILENT
    dispatcher.handle("oui")
    assert plugin.done == []


def test_question_expires(env):
    dispatcher, plugin, clock = env
    dispatcher.handle("éteins l'ordinateur")
    clock.now += PENDING_TTL + 1
    dispatcher.handle("oui")
    dispatcher.answer_confirmation(True)
    assert plugin.done == []


def test_bar_closed_clears_question(env):
    dispatcher, plugin, _ = env
    dispatcher.handle("éteins l'ordinateur")
    dispatcher.clear_pending()
    dispatcher.handle("oui")
    assert plugin.done == []


def test_new_command_abandons_question(env):
    dispatcher, plugin, _ = env
    dispatcher.handle("éteins l'ordinateur")
    dispatcher.handle("fais autre chose")
    dispatcher.handle("oui")
    assert plugin.done == ["danger.other"]


def test_yes_without_question(env):
    dispatcher, _, _ = env
    response = dispatcher.handle("oui")
    assert response.kind is ResponseKind.ANSWER
    assert "rien à confirmer" in response.text


@pytest.mark.parametrize("answer, picked", [("2", "WordPad"), ("le troisième", "Wordle"),
                                            ("Word", "Word"), ("wordpad", "WordPad")])
def test_choice_by_text(env, answer, picked):
    dispatcher, plugin, _ = env
    assert dispatcher.handle("ouvre word").kind is ResponseKind.CHOICES
    assert dispatcher.handle(answer).kind is ResponseKind.SILENT
    assert plugin.done == [picked]


def test_choice_by_button_and_bad_index(env):
    dispatcher, plugin, _ = env
    dispatcher.handle("ouvre word")
    assert dispatcher.answer_choice(7).kind is ResponseKind.ERROR
    dispatcher.handle("ouvre word")
    dispatcher.answer_choice(0)
    assert plugin.done == ["Word"]


def test_out_of_range_number_is_not_a_choice(env):
    dispatcher, plugin, _ = env
    dispatcher.handle("ouvre word")
    response = dispatcher.handle("9")
    assert plugin.done == []
    assert response.kind is ResponseKind.ERROR  # « 9 » n'est pas une commande


def test_suggestion_can_be_accepted(env):
    dispatcher, plugin, _ = env
    response = dispatcher.handle("fais chose")  # trop incertain pour agir seul
    assert response.kind is ResponseKind.CONFIRM
    assert "fais autre chose" in response.text
    assert plugin.done == []
    dispatcher.handle("oui")
    assert plugin.done == ["danger.other"]


def test_suggestion_can_be_refused(env):
    dispatcher, plugin, _ = env
    dispatcher.handle("fais chose")
    dispatcher.handle("non")
    assert plugin.done == []


@pytest.mark.parametrize("typo", ["ou", "nn", "ye", "o", "y", "ouii", "oiu", "si"])
def test_short_typos_never_confirm_a_shutdown(env, typo):
    dispatcher, plugin, _ = env
    dispatcher.handle("éteins l'ordinateur")
    dispatcher.handle(typo)
    assert plugin.done == []
