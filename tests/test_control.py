"""Enchaîner des actions : « puis », attendre une appli, activer un bouton, recettes de
jeux. Sur de fausses fenêtres : aucune vraie appli n'est lue ni touchée."""

import time

import pytest

from tests.test_shortcuts import routine
from tests.test_v1_acceptance import World
from willow.core import shortcuts
from willow.core.history import History
from willow.core.shortcut_check import ShortcutChecker
from willow.core.shortcuts import ShortcutBook
from willow.plugins.base import ResponseKind
from willow.services import ui_automation
from willow.services.app_control import AppControl
from willow.services.app_index import AppEntry
from willow.services.ui_automation import Control
from willow.services.window_control import AppWindow
from willow.ui.command_runner import CommandRunner

LAUNCHER = AppWindow(7, "minecraftlauncher.exe", ("Minecraft Launcher", "MinecraftLauncher"))
STEAM = AppWindow(8, "steam.exe", ("Steam",))
PLAY = Control("button", "JOUER", invokable=True)


class FakeScreen:
    """Fenêtres et boutons. changes[i] est appliqué au i-ème regard."""

    CLICKABLE = ui_automation.CLICKABLE

    def __init__(self):
        self.windows, self.buttons, self.clicked = [], {}, []
        self.now, self.responding, self.changes = 0.0, True, {}
        self.gone = False

    def pause(self, seconds):
        self.now += seconds
        change = self.changes.pop(round(self.now / 0.5), None)
        if change:
            return change()

    def list_windows(self, include_minimized=True):
        return list(self.windows)

    def is_responding(self, handle):
        return self.responding

    def controls(self, handle, *kinds):
        return [c for c in self.buttons.get(handle, []) if c.kind in kinds]

    def invoke(self, control):
        if self.gone:
            self.gone = False
            raise OSError("disparu")
        self.clicked.append(control.name)


class ControlWorld(World):
    def __init__(self, monkeypatch, apps=("Minecraft Launcher", "Steam", "Spotify", "Word")):
        super().__init__()
        self.screen = FakeScreen()
        ctx = self.dispatcher.ctx
        monkeypatch.setattr(ctx, "pause", self.screen.pause)
        control = AppControl(self.screen, self.screen, clock=lambda: self.screen.now)
        for plugin in ctx.plugins:
            if plugin.id in ("control", "games"):
                plugin._control = control
            if plugin.id == "apps":
                plugin.index._entries = [AppEntry(n, f"id:{n}", "appsfolder") for n in apps]


@pytest.fixture
def world(monkeypatch):
    return ControlWorld(monkeypatch)


# --- « Puis » -------------------------------------------------------------------------


@pytest.mark.parametrize("said", [
    "ouvre Steam puis Spotify", "ouvre Steam, puis ouvre Spotify", "Willow, ouvre Steam et puis Spotify",
    "open Steam then Spotify", "open Steam and then open Spotify", "ouvre Steam ensuite Spotify",
])
def test_two_commands_in_one_sentence(world, said):
    assert world.say(said).kind is ResponseKind.SILENT
    assert world.done == [("appli", "Steam"), ("appli", "Spotify")]


@pytest.mark.parametrize("said, commands", [
    ("ouvre Steam puis Spotify puis volume à 30",
     ["ouvre Steam", "ouvre Spotify", "volume à 30"]),
    ("ouvre Steam puis rappelle-moi de manger puis dormir à 18h",
     ["ouvre Steam", "rappelle-moi de manger puis dormir à 18h"]),
    # Un texte peut contenir « puis » : pas de coupure.
    ("rappelle-moi de sortir le chien puis ouvre la porte à 18h", None),
    ("cherche omelette puis ouvre YouTube", None),
    ("quand je dis mode jeu, ouvre Steam puis Spotify", None),
    ("volume à 30 puis blabla", None),  # un morceau incompris
    ("ouvre Steam puis oui", ["ouvre Steam", "ouvre oui"]),  # jamais un « oui »
    ("ouvre Steam puis", None),
    ("ouvre Steam", None),
])
def test_split_only_when_every_part_is_understood(world, said, commands):
    assert world.dispatcher.split_chain(said) == commands


def test_chain_stops_at_the_first_failure(world):
    response = world.say("ouvre Steam puis clique sur Jouer dans Word puis ouvre Spotify")
    assert response.kind is ResponseKind.ERROR and "étape 2 sur 3" in response.text
    assert world.done == [("appli", "Steam")]


def test_chain_confirms_once_before_starting(world):
    assert world.say("ouvre Steam puis verrouille le pc").kind is ResponseKind.CONFIRM
    assert world.done == []
    world.say("oui")
    assert world.done == [("appli", "Steam")]
    assert world.system.calls == [("lock_workstation",)]


def test_chain_with_a_reminder_keeps_its_text_out_of_the_history(world):
    ctx = world.dispatcher.ctx
    ctx.history = History(ctx.settings)
    world.say("ouvre Steam puis rappelle-moi d'appeler Léa à 18h")
    world.say("ouvre Steam puis Spotify")
    assert ctx.history.commands() == [("", "chain.run"), ("ouvre Steam puis Spotify", "chain.run")]


def test_then_works_in_a_shortcut_step(world):
    ctx = world.dispatcher.ctx
    shortcuts.save(ctx.settings, [routine("Jeu", ("mode jeu",), ("ouvre Steam puis Spotify",))])
    world.dispatcher.shortcuts = ShortcutBook(ctx.settings)
    world.say("mode jeu")
    assert world.done == [("appli", "Steam"), ("appli", "Spotify")]
    check = ShortcutChecker(world.dispatcher).step("ouvre Steam puis éteins le pc")
    assert check.ok and check.confirm


# --- Attendre --------------------------------------------------------------------------


def test_wait_until_the_app_is_there(world):
    world.screen.changes = {4: lambda: world.screen.windows.append(STEAM)}
    assert world.say("attends que Steam soit prêt").kind is ResponseKind.SILENT
    assert world.screen.now == 2.5  # vue deux fois de suite


def test_wait_gives_up_and_says_so(world):
    world.screen.windows, world.screen.responding = [STEAM], False
    response = world.say("attends que Steam soit prêt")
    assert response.kind is ResponseKind.ERROR and "60 secondes" in response.text


def test_wait_some_seconds(world):
    assert world.say("attends 10 secondes").kind is ResponseKind.SILENT
    assert world.screen.now == 10


def test_never_mind_stops_a_routine(world):
    world.screen.changes = {3: lambda: world.dispatcher.interrupt() or True}
    assert world.say("attends Steam puis ouvre Spotify").kind is ResponseKind.SILENT
    assert world.done == []
    world.say("ouvre Spotify")  # la commande suivante n'est pas annulée
    assert world.done == [("appli", "Spotify")]


def test_never_mind_reaches_a_running_wait(qapp, monkeypatch):
    world = World()  # vraie attente, vrai fil des commandes
    runner = CommandRunner(world.dispatcher)
    runner.submit("attends 60 secondes puis ouvre Spotify")
    time.sleep(0.2)
    started = time.monotonic()
    runner.submit("laisse tomber")
    assert runner.wait(5000)
    assert time.monotonic() - started < 3 and world.done == []


# --- Cliquer ---------------------------------------------------------------------------


@pytest.mark.parametrize("said", [
    "clique sur Jouer dans Minecraft Launcher", "click Play in Minecraft Launcher",
    "clique sur Jouer",
])
def test_click_by_name_in_both_languages(world, said):
    world.screen.windows, world.screen.buttons = [LAUNCHER], {7: [PLAY]}
    assert world.say(said).kind is ResponseKind.SILENT
    assert world.screen.clicked == ["JOUER"]


@pytest.mark.parametrize("buttons, message", [
    ([], "ne trouve pas"),
    ([Control("button", "Jouer plus tard", invokable=True)], "ne trouve pas"),  # nom exact
    ([Control("text", "JOUER")], "ne trouve pas"),
    ([PLAY, PLAY], "plusieurs"),
    ([Control("button", "JOUER", enabled=False, invokable=True)], "grisé"),
])
def test_never_clicks_at_random(world, buttons, message):
    world.screen.windows, world.screen.buttons = [LAUNCHER], {7: buttons}
    response = world.say("clique sur Jouer dans Minecraft Launcher")
    assert response.kind is ResponseKind.ERROR and message in response.text
    assert world.screen.clicked == []


def test_real_button_wins_over_a_link(world):
    world.screen.windows = [LAUNCHER]
    world.screen.buttons = {7: [Control("link", "Jouer", invokable=True), PLAY]}
    world.say("clique sur Jouer dans Minecraft Launcher")
    assert world.screen.clicked == ["JOUER"]


def test_button_that_moves_is_tried_again(world):
    world.screen.windows, world.screen.buttons = [LAUNCHER], {7: [PLAY]}
    world.screen.gone = True
    assert world.say("clique sur Jouer dans Minecraft Launcher").kind is ResponseKind.SILENT
    assert world.screen.clicked == ["JOUER"]


@pytest.mark.parametrize("button", ["Acheter", "Buy now", "Supprimer le compte", "Désinstaller"])
def test_risky_buttons_are_refused(world, button):
    world.screen.windows = [STEAM]
    world.screen.buttons = {8: [Control("button", button, invokable=True)]}
    assert world.say(f"clique sur {button} dans Steam").kind is ResponseKind.ERROR
    assert world.screen.clicked == []


# --- Recettes de jeux ------------------------------------------------------------------


@pytest.mark.parametrize("said", ["lance Minecraft", "lance le jeu Minecraft", "launch Minecraft"])
def test_game_from_a_closed_launcher(world, said):
    def ready():
        world.screen.windows, world.screen.buttons = [LAUNCHER], {7: [PLAY]}

    world.screen.changes = {20: ready}
    assert world.say(said).kind is ResponseKind.SILENT
    assert world.done == [("appli", "Minecraft Launcher")]
    assert world.screen.clicked == ["JOUER"]


def test_game_from_an_open_launcher(world):
    world.screen.windows, world.screen.buttons = [LAUNCHER], {7: [PLAY]}
    world.say("lance Minecraft")
    assert world.done == [] and world.screen.clicked == ["JOUER"]


def test_game_says_when_the_launcher_is_not_ready(world):
    world.screen.windows = [LAUNCHER]
    response = world.say("lance Minecraft")
    assert response.kind is ResponseKind.ERROR and "Minecraft Launcher" in response.text


def test_launcher_alone_can_still_be_opened(world):
    world.say("ouvre Minecraft Launcher")
    assert world.done == [("appli", "Minecraft Launcher")] and world.screen.clicked == []


def test_direct_shortcut_wins_over_the_recipe(monkeypatch):
    world = ControlWorld(monkeypatch, apps=("Minecraft Launcher", "Minecraft"))
    world.say("lance Minecraft")
    world.say("lance le jeu Minecraft")
    assert world.done == [("appli", "Minecraft")] * 2


def test_no_recipe_without_its_launcher(monkeypatch):
    world = ControlWorld(monkeypatch, apps=("Steam",))
    assert world.say("lance Minecraft").kind is not ResponseKind.SILENT
    assert world.done == []
