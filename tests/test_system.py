"""Plugin Contrôle du PC, sur un faux système (rien n'est réellement modifié)."""

import pytest

from tests.fakes import FakeSystem
from willow.core.dispatcher import Dispatcher
from willow.core.i18n import Translator
from willow.core.numbers import parse_level, parse_number
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.plugins import create_plugins
from willow.plugins.base import PluginContext, ResponseKind
from willow.plugins.media import MediaPlugin
from willow.plugins.system import SystemPlugin


@pytest.fixture
def env():
    system = FakeSystem(volume=40, brightness=70)
    plugins = [
        SystemPlugin(backend=system) if isinstance(p, SystemPlugin)
        else MediaPlugin(backend=system) if isinstance(p, MediaPlugin)
        else p
        for p in create_plugins()
    ]
    for p in plugins:  # pas d'index d'applis réel ni de navigateur
        if p.id == "apps":
            p.index._builder = lambda: []
            p._launch = lambda e: None
        if p.id == "web":
            p._open_url = lambda url: None
    ctx = PluginContext(Settings.load(settings_path()), Translator("fr"))
    return Dispatcher(plugins, ctx), system


def test_microphone_is_never_the_speaker_volume(env):
    dispatcher, system = env
    response = dispatcher.handle("mets le son du micro à 75%")
    assert response.kind is ResponseKind.ANSWER and "Entrée" in response.text
    assert system.calls == []


@pytest.mark.parametrize(
    "text, value",
    [("50", 50), ("50 %", 50), ("cinquante", 50), ("soixante-quinze", 75), ("vingt et un", 21),
     ("quatre-vingt-dix", 90), ("quatre vingts", 80), ("soixante dix neuf", 79), ("cent", 100),
     ("twenty five", 25), ("ninety", 90), ("1,5", 1.5), ("rien du tout", None)],
)
def test_parse_number(text, value):
    assert parse_number(text) == value


@pytest.mark.parametrize(
    "text, level",
    [("50", 50), ("à fond", 100), ("max", 100), ("la moitié", 50), ("zéro", 0), ("0", 0),
     ("150", None), ("beaucoup", None)],
)
def test_parse_level(text, level):
    assert parse_level(text) == level


@pytest.mark.parametrize(
    "command, volume",
    [
        ("monte le son à 80", 80), ("monte le son de 20", 60), ("baisse le volume de 10", 30),
        ("monte le son un peu", 50), ("volume à 50", 50),
        ("monte le son", 50), ("plus fort", 50), ("volume up", 50), ("turn it up", 50),
        ("baisse le son", 30), ("moins fort", 30), ("volume down", 30),
        ("volume à 50", 50), ("mets le volume à 75 %", 75), ("volume à fond", 100),
        ("set the volume to twenty", 20), ("volume 0", 0), ("mets le son à cinquante", 50),
    ],
)
def test_volume(env, command, volume):
    dispatcher, system = env
    assert dispatcher.handle(command).kind is ResponseKind.SILENT
    assert system.volume == volume


def test_volume_stays_in_bounds(env):
    dispatcher, system = env
    system.volume = 95
    dispatcher.handle("monte le son")
    assert system.volume == 100
    system.volume = 5
    dispatcher.handle("baisse le son")
    assert system.volume == 0


def test_bad_level(env):
    dispatcher, system = env
    response = dispatcher.handle("volume à 300")
    assert response.kind is ResponseKind.ERROR
    assert system.volume == 40


@pytest.mark.parametrize("command, muted", [("coupe le son", True), ("mute", True),
                                            ("mets en sourdine", True)])
def test_mute(env, command, muted):
    dispatcher, system = env
    dispatcher.handle(command)
    assert system.muted is muted
    dispatcher.handle("remets le son")
    assert system.muted is False


def test_volume_question(env):
    dispatcher, _ = env
    response = dispatcher.handle("quel est le volume")
    assert response.kind is ResponseKind.ANSWER
    assert "40" in response.text


@pytest.mark.parametrize(
    "command, brightness",
    [("luminosité à 50", 50), ("mets la luminosité à 30", 30), ("brightness 80", 80),
     ("augmente la luminosité", 80), ("baisse la luminosité", 60), ("brighter", 80),
     ("luminosité à fond", 100)],
)
def test_brightness(env, command, brightness):
    dispatcher, system = env
    assert dispatcher.handle(command).kind is ResponseKind.SILENT
    assert system.brightness == brightness


def test_brightness_unavailable(env):
    dispatcher, system = env
    system.brightness = None
    response = dispatcher.handle("luminosité à 50")
    assert response.kind is ResponseKind.ERROR
    assert "écran" in response.text


@pytest.mark.parametrize(
    "command, action",
    [
        ("verrouille", "lock_workstation"), ("verrouille le pc", "lock_workstation"),
        ("lock", "lock_workstation"),
        ("éteins l'ordinateur", "shutdown_computer"), ("éteins le PC", "shutdown_computer"),
        ("eteins l'ordi", "shutdown_computer"), ("shut down the computer", "shutdown_computer"),
        ("turn off the computer", "shutdown_computer"),
        ("redémarre l'ordinateur", "restart_computer"), ("reboot", "restart_computer"),
        ("restart the computer", "restart_computer"),
    ],
)
def test_power_actions_need_confirmation(env, command, action):
    dispatcher, system = env
    response = dispatcher.handle(command)
    assert response.kind is ResponseKind.CONFIRM
    assert system.calls == []  # rien avant le oui
    dispatcher.handle("oui")
    assert system.calls == [(action,)]


@pytest.mark.parametrize("answer", ["non", "laisse tomber", "ouvre youtube", "ou", "nn"])
def test_power_action_never_runs_without_yes(env, answer):
    dispatcher, system = env
    dispatcher.handle("éteins l'ordinateur")
    dispatcher.handle(answer)
    dispatcher.handle("oui")  # trop tard : la question est abandonnée
    assert system.calls == []


@pytest.mark.parametrize("command", ["éteins-toi", "shut down", "quitte", "turn off"])
def test_shutdown_without_object_quits_willow_not_pc(env, command):
    dispatcher, system = env
    response = dispatcher.handle(command)
    assert response.app_command == "quit"
    assert system.calls == []


@pytest.mark.parametrize("command", ["redémarre", "éteins", "arrête", "eteint", "redemare",
                                     "éteins le", "shut", "restart"])
def test_bare_verbs_never_touch_the_pc(env, command):
    # Sans objet explicite, jamais d'extinction ni de redémarrage du PC,
    # même en acceptant une éventuelle suggestion.
    dispatcher, system = env
    dispatcher.handle(command)
    dispatcher.handle("oui")
    dispatcher.handle("oui")
    assert system.calls == []


def test_bare_eteins_quits_willow(env):
    dispatcher, _ = env
    assert dispatcher.handle("éteins").app_command == "quit"


def test_power_failure_is_reported(env):
    dispatcher, system = env
    system.fail.add("lock_workstation")
    dispatcher.handle("verrouille")
    assert dispatcher.handle("oui").kind is ResponseKind.ERROR
