import pytest

from willow.core.dispatcher import Dispatcher
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.plugins.assistant import AssistantPlugin
from willow.plugins.base import IntentSpec, Plugin, PluginContext, ResponseKind, answer, silent


class FakePlugin(Plugin):
    id = "fake"
    help_key = "help.assistant"
    intents = (
        IntentSpec("fake.ok", ("fais le truc",), ("do the thing",)),
        IntentSpec("fake.crash", ("plante maintenant",), ("crash now",)),
        IntentSpec("fake.bad", ("renvoie n'importe quoi",), ("return garbage",)),
        IntentSpec("fake.danger", ("détruis tout",), ("destroy everything",), confirm=True),
    )

    def __init__(self):
        self.calls = []

    def execute(self, intent, params, ctx):
        self.calls.append(intent)
        if intent == "fake.crash":
            raise RuntimeError("boum")
        if intent == "fake.bad":
            return "pas une réponse"
        return silent()


@pytest.fixture
def setup():
    ctx = PluginContext(Settings.load(settings_path()), Translator("fr"))
    fake = FakePlugin()
    return Dispatcher([AssistantPlugin(), fake], ctx), fake


def test_success_is_silent(setup):
    dispatcher, fake = setup
    assert dispatcher.handle("fais le truc").kind is ResponseKind.SILENT
    assert fake.calls == ["fake.ok"]


def test_crashing_plugin_gives_clear_error(setup):
    dispatcher, _ = setup
    response = dispatcher.handle("plante maintenant")
    assert response.kind is ResponseKind.ERROR
    assert "journal" in response.text


def test_bad_return_value_is_caught(setup):
    dispatcher, _ = setup
    assert dispatcher.handle("renvoie n'importe quoi").kind is ResponseKind.ERROR


def test_confirmation_required_before_execution(setup):
    dispatcher, fake = setup
    response = dispatcher.handle("détruis tout")
    assert response.kind is ResponseKind.CONFIRM
    assert fake.calls == []  # rien n'est fait avant le oui
    assert dispatcher.safe_call(response.on_yes).kind is ResponseKind.SILENT
    assert fake.calls == ["fake.danger"]


def test_not_understood_is_reported(setup):
    dispatcher, _ = setup
    response = dispatcher.handle("zorglub bidule")
    assert response.kind is ResponseKind.ERROR
    assert "zorglub bidule" in response.text


def test_help_lists_plugins(setup):
    dispatcher, _ = setup
    response = dispatcher.handle("qu'est-ce que tu sais faire")
    assert response.kind is ResponseKind.ANSWER
    assert response.text.count("•") == 2


def test_app_commands(setup):
    dispatcher, _ = setup
    assert dispatcher.handle("Willow, pause").app_command == "pause"
    assert dispatcher.handle("éteins-toi").app_command == "quit"
    assert dispatcher.handle("ouvre les réglages").app_command == "settings"


def test_duplicate_intents_are_refused():
    ctx = PluginContext(Settings.load(settings_path()), Translator("fr"))
    with pytest.raises(ValueError):
        Dispatcher([AssistantPlugin(), AssistantPlugin()], ctx)


def test_safe_call_catches_errors(setup):
    dispatcher, _ = setup
    assert dispatcher.safe_call(lambda: 1 / 0).kind is ResponseKind.ERROR
    assert dispatcher.safe_call(lambda: answer("ok")).text == "ok"
