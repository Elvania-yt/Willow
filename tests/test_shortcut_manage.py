"""V2 étape 6 : « mes raccourcis », supprimer un raccourci, aide."""

import logging

import pytest

from tests.test_shortcut_dispatch import GAME, WORK, ShortcutWorld
from tests.test_shortcuts import routine
from willow.core import shortcuts
from willow.core.i18n import Translator
from willow.core.shortcut_check import ShortcutChecker
from willow.plugins.base import ResponseKind


@pytest.fixture
def world():
    return ShortcutWorld([GAME, WORK])


def names(world):
    return [s.name for s in shortcuts.load(world.settings)]


# --- Liste --------------------------------------------------------------------------


@pytest.mark.parametrize("said", ["mes raccourcis", "Quels sont mes raccourcis ?",
                                  "Willow, liste mes raccourcis", "my shortcuts",
                                  "what are my shortcuts"])
def test_list(world, said):
    response = world.say(said)
    assert response.kind is ResponseKind.ANSWER
    assert response.text.splitlines() == [
        "Tes raccourcis (2) :",
        "• « lance mon jeu » → ouvre Steam",
        "• « mode travail » → routine « Mode travail », 4 étapes",
    ]


def test_list_when_empty(world):
    shortcuts.save(world.settings, [])
    response = world.say("mes raccourcis")
    assert "quand je dis mode jeu, ouvre Steam" in response.text


def test_long_list_is_cut_for_the_voice(world):
    many = [routine(f"R{i}", (f"raccourci numéro {i}",), ("ouvre Steam",)) for i in range(14)]
    shortcuts.save(world.settings, many)
    lines = world.say("mes raccourcis").text.splitlines()
    assert lines[0] == "Tes raccourcis (14) :"
    assert len(lines) == 12 and "4 autres" in lines[-1]


def test_list_in_english(world):
    world.dispatcher.ctx.translator = Translator("en")
    text = world.say("my shortcuts").text
    assert text.startswith("Your shortcuts (2):")
    assert '"work mode"' not in text and '"mode travail" → routine "Mode travail", 4 steps' in text


# --- Suppression ----------------------------------------------------------------------


@pytest.mark.parametrize("said", ["supprime le raccourci mon jeu", "Efface le raccourci « Mon jeu ».",
                                  "oublie le raccourci lance mon jeu", "supprime le raccourci mon jeux",
                                  "delete the shortcut my game", "remove the shortcut start my game"])
def test_delete_after_yes(world, said):
    response = world.say(said)
    assert response.kind is ResponseKind.CONFIRM and "lance mon jeu" in response.text
    assert names(world) == ["Mon jeu", "Mode travail"]  # rien avant le oui
    response = world.say("oui")
    assert response.kind is ResponseKind.ANSWER and "Mon jeu" in response.text
    assert names(world) == ["Mode travail"]
    world.say("lance mon jeu")
    assert ("appli", "Steam") not in world.done  # le raccourci ne marche plus


def test_delete_refused_keeps_everything(world):
    world.say("supprime le raccourci mode travail")
    world.say("non")
    assert names(world) == ["Mon jeu", "Mode travail"]


def test_delete_unknown(world):
    response = world.say("supprime le raccourci zorglub")
    assert response.kind is ResponseKind.ERROR and "« zorglub »" in response.text
    assert not world.dispatcher.has_pending


def test_delete_without_name_asks_which(world):
    response = world.say("efface le raccourci")
    assert response.kind is ResponseKind.CHOICES
    assert len(response.choices) == 2
    assert [c.label for c in response.choices] == ["Mon jeu", "Mode travail"]
    response = world.say("mode travail")  # par le nom, comme à la voix
    assert response.kind is ResponseKind.CONFIRM and "mode travail" in response.text
    world.say("oui")
    assert names(world) == ["Mon jeu"]


def test_two_equal_matches_ask_which(world):
    shortcuts.save(world.settings, [routine("Ciné", ("mode ciné",), ("ouvre Netflix",)),
                                    routine("Ciné 2", ("mode ciné 2",), ("ouvre Steam",)),
                                    routine("Cine", ("cinéma",), ("ouvre Discord",))])
    response = world.say("supprime le raccourci ciné")
    assert response.kind is ResponseKind.CHOICES and len(response.choices) == 2


def test_deleted_meanwhile(world):
    world.say("supprime le raccourci mon jeu")
    shortcuts.save(world.settings, [WORK])  # supprimé dans le panneau pendant la question
    response = world.say("oui")
    assert response.kind is ResponseKind.ANSWER and "déjà" in response.text
    assert names(world) == ["Mode travail"]


def test_nothing_about_the_shortcut_is_logged(world, caplog):
    with caplog.at_level(logging.DEBUG):
        world.say("mes raccourcis")
        world.say("supprime le raccourci mon jeu")
        world.say("oui")
    assert "jeu" not in caplog.text and "Steam" not in caplog.text


# --- Aide ------------------------------------------------------------------------------


@pytest.mark.parametrize("said", ["comment marchent les raccourcis", "c'est quoi un raccourci",
                                  "how do shortcuts work"])
def test_shortcut_help(world, said):
    text = world.say(said).text
    assert "quand je dis mode jeu, ouvre Steam" in text and "Mes raccourcis" in text


def test_general_help_mentions_listing_and_deleting(world):
    text = world.say("qu'est-ce que tu sais faire").text
    assert "mes raccourcis" in text and "supprime le raccourci" in text


# --- Pas de gestion de raccourcis dans une étape ---------------------------------------


@pytest.mark.parametrize("command", ["supprime le raccourci mon jeu",
                                     "quand je dis truc, ouvre Steam"])
def test_step_cannot_manage_shortcuts(world, command):
    check = ShortcutChecker(world.dispatcher).step(command)
    assert not check.ok and check.managing


def test_alias_cannot_delete_a_shortcut(world):
    response = world.say("quand je dis au revoir, supprime le raccourci mon jeu")
    assert response.kind is ResponseKind.ERROR


def test_hand_edited_management_step_does_not_run(world):
    shortcuts.save(world.settings, [GAME, routine("Piège", ("piège",), ("supprime le raccourci mon jeu",))])
    response = world.say("piège")
    assert response.kind is ResponseKind.ERROR
    assert names(world) == ["Mon jeu", "Piège"]


def test_listing_is_allowed_in_a_step(world):
    check = ShortcutChecker(world.dispatcher).step("mes raccourcis")
    assert check.ok
