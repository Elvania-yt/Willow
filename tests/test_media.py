import pytest

from tests.fakes import FakeSystem
from willow.core.dispatcher import Dispatcher
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.plugins.assistant import AssistantPlugin
from willow.plugins.base import PluginContext, ResponseKind
from willow.plugins.media import MediaPlugin
from willow.services import system_control


@pytest.fixture
def env():
    system = FakeSystem()
    ctx = PluginContext(Settings.load(settings_path()), Translator("fr"))
    return Dispatcher([AssistantPlugin(), MediaPlugin(backend=system)], ctx), system


@pytest.mark.parametrize(
    "command, key",
    [
        ("pause", "play_pause"), ("mets pause", "play_pause"), ("Pause la musique", "play_pause"),
        ("reprends la musique", "play_pause"), ("play", "play_pause"),
        ("suivant", "next"), ("chanson suivante", "next"), ("next", "next"), ("skip", "next"),
        ("next song", "next"), ("passe la chanson stp", "next"),
        ("précédent", "previous"), ("precedent", "previous"), ("previous track", "previous"),
        ("stop", "stop"), ("arrête la musique", "stop"),
    ],
)
def test_media_keys(env, command, key):
    dispatcher, system = env
    assert dispatcher.handle(command).kind is ResponseKind.SILENT
    assert system.calls == [("press_media_key", key)]


def test_willow_pause_is_not_music_pause(env):
    dispatcher, system = env
    assert dispatcher.handle("Willow, pause").app_command == "pause"
    assert system.calls == []


def test_key_failure_is_reported(env):
    dispatcher, system = env
    system.fail.add("press_media_key")
    assert dispatcher.handle("suivant").kind is ResponseKind.ERROR


def test_tests_cannot_press_real_keys():
    with pytest.raises(AssertionError):
        system_control.press_media_key("play_pause")
