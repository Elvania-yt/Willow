"""Plugin Fermer, sur de fausses fenêtres (aucune vraie fenêtre n'est touchée)."""

import pytest

from willow.core.dispatcher import Dispatcher
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.plugins import create_plugins
from willow.plugins.base import PluginContext, ResponseKind
from willow.plugins.close import ClosePlugin
from willow.services import window_control
from willow.services.window_control import AppWindow, window_labels


class FakeWindows:
    def __init__(self, windows):
        self.windows, self.closed, self.refuse = windows, [], False

    def list_windows(self, include_minimized=True):
        return list(self.windows)

    def close_window(self, handle):
        if self.refuse:
            raise OSError(5, "refusé")
        self.closed.append(handle)


@pytest.fixture
def env():
    fake = FakeWindows([
        AppWindow(1, "chrome.exe", ("Google Chrome", "chrome")),
        AppWindow(2, "spotify.exe", ("Spotify",)),
        AppWindow(3, "chrome.exe", ("Google Chrome", "chrome")),
        AppWindow(4, "winword.exe", ("Microsoft Word", "WINWORD")),
        AppWindow(5, "calculatrice", ("Calculatrice",)),
        AppWindow(6, "explorer.exe", window_control.EXPLORER_NAMES),
    ])
    plugins = [ClosePlugin(backend=fake) if p.id == "close" else p for p in create_plugins()]
    ctx = PluginContext(Settings.load(settings_path()), Translator("fr"))
    return Dispatcher(plugins, ctx), fake


@pytest.mark.parametrize("command, closed", [
    ("ferme Spotify", [2]), ("Willow, ferme Spotify stp", [2]), ("quitte spotfy", [2]),
    ("close Spotify", [2]), ("arrête Word", [4]), ("ferme l'appli Word", [4]),
    ("ferme Chrome", [1, 3]),  # toutes les fenêtres de l'appli
    ("close the calculator", [5]), ("ferme l'explorateur", [6]),
    ("ferme la fenêtre", [1]), ("close this window", [1]),  # celle du dessus
])
def test_closes_the_right_app_silently(env, command, closed):
    dispatcher, fake = env
    assert dispatcher.handle(command).kind is ResponseKind.SILENT
    assert fake.closed == closed


@pytest.mark.parametrize("command", ["ferme Photoshop", "ferme tout", "close everything"])
def test_app_without_window_is_reported(env, command):
    dispatcher, fake = env
    response = dispatcher.handle(command)
    assert response.kind is ResponseKind.ERROR and response.app_command is None
    assert fake.closed == []


def test_unsure_name_asks_first(env):
    dispatcher, fake = env
    assert dispatcher.handle("ferme spoti").kind is ResponseKind.CONFIRM
    assert fake.closed == []
    dispatcher.handle("oui")
    assert fake.closed == [2]


@pytest.mark.parametrize("command", ["ferme-toi", "ferme Willow", "ferme l'appli Willow"])
def test_willow_itself(env, command):
    dispatcher, fake = env
    assert dispatcher.handle(command).app_command == "quit" and fake.closed == []


@pytest.mark.parametrize("command", ["ferme le pc", "ferme l'ordinateur", "arrête mon pc"])
def test_computer_is_never_an_app(env, command):
    dispatcher, fake = env
    response = dispatcher.handle(command)
    assert response.kind is ResponseKind.CONFIRM and "teindre" in response.text
    assert fake.closed == []


def test_no_window_and_refusal(env):
    dispatcher, fake = env
    fake.refuse = True
    assert dispatcher.handle("ferme Spotify").kind is ResponseKind.ERROR
    fake.windows = []
    assert dispatcher.handle("ferme la fenêtre").kind is ResponseKind.ERROR


@pytest.mark.parametrize("args, labels", [
    # Un document ou une page ne donne jamais son nom à la fenêtre.
    ((r"C:\W\notepad.exe", "Bloc-notes", "Discord - Bloc-notes", "Notepad"),
     ("Bloc-notes", "notepad")),
    ((r"C:\A\Discord.exe", "Discord", "Discord", "X"), ("Discord",)),
    ((r"C:\W\ApplicationFrameHost.exe", "Application Frame Host", "Calculatrice", "X"),
     ("Calculatrice",)),
    ((r"C:\J\javaw.exe", "OpenJDK", "Minecraft 1.21", "GLFW30"), ("Minecraft 1.21",)),
    ((r"C:\W\explorer.exe", "Explorateur Windows", "Documents", "CabinetWClass"),
     window_control.EXPLORER_NAMES),
])
def test_window_labels(args, labels):
    assert window_labels(*args) == labels


def test_tests_cannot_close_real_windows():
    with pytest.raises(AssertionError):
        window_control.close_window(1)
