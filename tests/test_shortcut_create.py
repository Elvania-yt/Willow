"""V2 étape 5 : « quand je dis X, fais Y » crée un alias, après confirmation."""

import pytest

from tests.test_shortcut_dispatch import GAME, WORK, ShortcutWorld
from tests.test_shortcuts import routine
from willow.core import shortcuts
from willow.core.shortcuts import Step
from willow.plugins.base import ResponseKind
from willow.plugins.shortcuts import split_alias


@pytest.fixture
def world():
    return ShortcutWorld([GAME, WORK])


def names(world):
    return [s.name for s in shortcuts.load(world.settings)]


@pytest.mark.parametrize("rest, expected", [
    ("mode cinéma, ouvre Netflix", ("mode cinéma", "ouvre Netflix")),
    ("mode cinéma, fais ouvre Netflix.", ("mode cinéma", "ouvre Netflix")),
    ("« mode cinéma » : « ouvre Netflix »", ("mode cinéma", "ouvre Netflix")),
    ("mode cinéma fais ouvre Netflix", ("mode cinéma", "ouvre Netflix")),
    ("musique alors lance Spotify", ("musique", "lance Spotify")),
    ("bonne nuit ça veut dire verrouille", ("bonne nuit", "verrouille")),
    ("movie time then open Netflix", ("movie time", "open Netflix")),
    ("movie time, open Netflix!", ("movie time", "open Netflix")),
    ("game mode means open Steam", ("game mode", "open Steam")),
    ("mode cinéma -> ouvre Netflix", ("mode cinéma", "ouvre Netflix")),
    ("mode cinéma", None),
    ("mode cinéma,", None),
    (", ouvre Netflix", None),
])
def test_split_alias(rest, expected):
    assert split_alias(rest) == expected


def test_alias_is_created_after_yes(world):
    response = world.say("quand je dis mode cinéma, ouvre Netflix")
    assert response.kind is ResponseKind.CONFIRM
    assert "« mode cinéma »" in response.text and "« ouvre Netflix »" in response.text
    assert names(world) == ["Mon jeu", "Mode travail"]  # rien avant le oui
    assert world.done == []
    response = world.say("oui")
    assert response.kind is ResponseKind.ANSWER and "mode cinéma" in response.text
    created = shortcuts.load(world.settings)[-1]
    assert created.name == "mode cinéma" and created.phrases == ("mode cinéma",)
    assert created.steps == (Step("ouvre Netflix"),)
    world.say("mode cinéma")
    assert world.done  # marche tout de suite
    assert world.say("Mode cinema !").kind is not ResponseKind.ERROR  # même avec des fautes


def test_no_creates_nothing(world):
    world.say("si je dis musique fais ouvre Spotify")
    world.say("non")
    assert names(world) == ["Mon jeu", "Mode travail"]


@pytest.mark.parametrize("said", [
    "Willow, quand je dis musique, ouvre Spotify",
    "Quand je te dis musique, ouvre Spotify.",
    "crée un raccourci musique : ouvre Spotify",
    "when I say music then open Spotify",
    "if I say music, open Spotify",
])
def test_phrasings(world, said):
    response = world.say(said)
    assert response.kind is ResponseKind.CONFIRM
    world.say("oui")
    assert shortcuts.load(world.settings)[-1].phrases[0].lower() in ("musique", "music")


def test_how_to_when_command_missing(world):
    response = world.say("quand je dis mode cinéma")
    assert response.kind is ResponseKind.ANSWER
    assert "quand je dis mode jeu, ouvre Steam" in response.text


def test_unknown_command_is_refused(world):
    response = world.say("quand je dis mode x, zorglub le machin")
    assert response.kind is ResponseKind.ERROR and "zorglub" in response.text
    assert not world.dispatcher.has_pending


def test_phrase_of_another_shortcut_is_refused_with_its_name(world):
    response = world.say("quand je dis lance mon jeu, ouvre Discord")
    assert response.kind is ResponseKind.ERROR and "« Mon jeu »" in response.text
    assert names(world) == ["Mon jeu", "Mode travail"]


@pytest.mark.parametrize("phrase", ["oui", "non", "laisse tomber", "yes"])
def test_dialog_words_are_refused(world, phrase):
    response = world.say(f"quand je dis {phrase}, ouvre Steam")
    assert response.kind is ResponseKind.ERROR
    assert "ne peuvent pas lancer un raccourci" in response.text


def test_step_cannot_be_another_shortcut(world):
    response = world.say("quand je dis au boulot, mode travail")
    assert response.kind is ResponseKind.ERROR and "un autre" in response.text


def test_builtin_conflict_is_announced(world):
    response = world.say("quand je dis ouvre Spotify, ouvre Deezer")
    assert response.kind is ResponseKind.CONFIRM and "passera avant" in response.text
    world.say("oui")
    world.say("ouvre Spotify")
    assert all("Spotify" not in str(item) for item in world.done)


def test_risky_alias_still_asks_each_time(world):
    world.say("quand je dis extinction des feux, éteins le pc")
    world.say("oui")
    response = world.say("extinction des feux")
    assert response.kind is ResponseKind.CONFIRM  # éteindre le PC reste confirmé


def test_list_changed_during_question_is_rechecked(world):
    world.say("quand je dis mode cinéma, ouvre Netflix")
    other = routine("Ciné", ("mode cinéma",), ("ouvre Steam",))
    shortcuts.save(world.settings, [GAME, WORK, other])  # créé entre-temps dans le panneau
    response = world.say("oui")
    assert response.kind is ResponseKind.ERROR and "« Ciné »" in response.text
    assert names(world) == ["Mon jeu", "Mode travail", "Ciné"]


def test_full_list_is_refused(world):
    many = [routine(f"R{i}", (f"raccourci numéro {i}",), ("ouvre Steam",))
            for i in range(shortcuts.MAX_SHORTCUTS)]
    shortcuts.save(world.settings, many)
    response = world.say("quand je dis mode cinéma, ouvre Netflix")
    assert response.kind is ResponseKind.ERROR and "100" in response.text


def test_long_phrase_is_refused(world):
    response = world.say("quand je dis " + "très " * 30 + "long, ouvre Steam")
    assert response.kind is not ResponseKind.CONFIRM  # refusé, ou mode d'emploi
    response = world.say("quand je dis " + "x" * 90 + ", ouvre Steam")
    assert response.kind is ResponseKind.ERROR and "80" in response.text


def test_help_mentions_shortcuts(world):
    response = world.say("qu'est-ce que tu sais faire")
    assert "quand je dis" in response.text


def test_nothing_about_the_shortcut_is_logged(world, caplog):
    import logging

    with caplog.at_level(logging.DEBUG):
        world.say("quand je dis code secret, ouvre Netflix")
        world.say("oui")
    assert "code secret" not in caplog.text and "Netflix" not in caplog.text


@pytest.mark.parametrize("said, phrase, command", [
    ("When I say music, time. Open Spotify", "music time", "Open Spotify"),  # virgule de Whisper
    ("quand je dis mode, cinéma. Ouvre Netflix", "mode cinéma", "Ouvre Netflix"),
    ("quand je dis X, cherche chats, chiens", "X", "cherche chats, chiens"),
    ("quand je dis version 1.5, ouvre Steam", "version 1.5", "ouvre Steam"),
])
def test_best_cut_is_chosen(world, said, phrase, command):
    response = world.say(said)
    assert response.kind is ResponseKind.CONFIRM
    assert f"« {phrase} »" in response.text and f"« {command} »" in response.text
