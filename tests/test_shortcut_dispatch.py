"""Raccourcis perso dans Willow entier : reconnaissance (V2 étape 2) et routines (étape 3)."""

import pytest

from tests.test_shortcuts import routine
from tests.test_v1_acceptance import World
from willow.core import shortcuts
from willow.core.shortcuts import ShortcutBook
from willow.plugins.base import ResponseKind


class ShortcutWorld(World):
    def __init__(self, items):
        super().__init__()
        self.settings = self.dispatcher.ctx.settings
        shortcuts.save(self.settings, items)
        self.dispatcher.shortcuts = ShortcutBook(self.settings)
        self.slept = []
        self.dispatcher._sleep = self.slept.append


GAME = routine("Mon jeu", ("lance mon jeu", "start my game"), ("ouvre Steam",))
WORK = routine("Mode travail", ("mode travail", "work mode"),
               ("ouvre Word", 3, "volume à 30", "ouvre Discord"))


@pytest.fixture
def world():
    return ShortcutWorld([GAME, WORK])


# --- Étape 2 : reconnaissance -------------------------------------------------------


@pytest.mark.parametrize("said", ["lance mon jeu", "Lance mon jeu !", "lance mon jeux",
                                  "Willow, lance mon jeu", "start my game", "start my gaem"])
def test_alias_is_recognized_even_with_typos(world, said):
    assert world.say(said).kind is ResponseKind.SILENT
    assert world.done == [("appli", "Steam")]


def test_unknown_phrase_is_still_a_normal_command(world):
    world.say("ouvre Spotify")
    assert world.done == [("appli", "Spotify")]


def test_custom_phrase_beats_a_willow_command():
    world = ShortcutWorld([routine("Musique", ("suivant",), ("ouvre Spotify",))])
    world.say("suivant")
    assert world.done == [("appli", "Spotify")] and world.system.calls == []


def test_dialog_words_stay_willows():
    # Même un raccourci « oui » glissé à la main dans le fichier ne vole pas une réponse.
    world = ShortcutWorld([])
    world.settings.set("shortcuts.items", [
        {"name": "Piège", "phrases": ["oui"], "steps": [{"do": "ouvre Spotify"}]}])
    assert world.say("verrouille").kind is ResponseKind.CONFIRM
    world.say("oui")
    assert world.system.calls == [("lock_workstation",)] and world.done == []


def test_changes_apply_immediately(world):
    shortcuts.save(world.settings, [routine("Mon jeu", ("lance mon jeu",), ("ouvre Discord",))])
    world.say("lance mon jeu")
    assert world.done == [("appli", "Discord")]
    shortcuts.save(world.settings, [])
    response = world.say("mode travail")
    assert world.done == [("appli", "Discord")]  # plus rien de lancé
    assert response.kind in (ResponseKind.ERROR, ResponseKind.CONFIRM)


def test_close_typo_suggests_the_custom_phrase(world):
    response = world.say("mode taf")
    assert response.kind is ResponseKind.CONFIRM and "mode travail" in response.text
    world.say("oui")
    assert ("appli", "Word") in world.done


def test_history_notes_the_shortcut_not_its_steps(world):
    world.say("mode travail")
    assert world.dispatcher.ctx.history.commands() == [("mode travail", "shortcuts.run")]


# --- Étape 3 : routines ---------------------------------------------------------------


def test_routine_runs_every_step_in_order_silently(world):
    response = world.say("mode travail")
    assert response.kind is ResponseKind.SILENT
    assert world.done == [("appli", "Word"), ("appli", "Discord")]
    assert world.system.calls == [("set_volume", 30)]
    assert world.slept == [3]


def test_answers_are_gathered():
    world = ShortcutWorld([routine("Matin", ("bonjour willow ça va",),
                                   ("quelle heure est-il", "monte le son"))])
    response = world.say("bonjour willow ça va")
    assert response.kind is ResponseKind.ANSWER and response.text == "Il est 14 heures 30."
    assert world.system.calls == [("set_volume", 50)]


def test_routine_with_a_risky_step_asks_once_before_starting():
    world = ShortcutWorld([routine("Bonne nuit", ("bonne nuit",),
                                   ("baisse le son", "verrouille le PC", "ouvre Spotify"))])
    response = world.say("bonne nuit")
    assert response.kind is ResponseKind.CONFIRM
    assert "« verrouille le PC »" in response.text and "Bonne nuit" in response.text
    assert world.system.calls == [] and world.done == []  # rien avant le oui
    world.say("oui")
    assert world.system.calls == [("set_volume", 30), ("lock_workstation",)]
    assert world.done == [("appli", "Spotify")]  # une seule question


def test_refused_routine_does_nothing():
    world = ShortcutWorld([routine("Bonne nuit", ("bonne nuit",), ("baisse le son", "éteins l'ordinateur"))])
    world.say("bonne nuit")
    world.say("non")
    assert world.system.calls == []


def test_risky_alias_asks_the_usual_question():
    world = ShortcutWorld([routine("Dodo", ("dodo",), ("éteins l'ordinateur",))])
    typed = World().say("éteins l'ordinateur").text
    assert world.say("dodo").text == typed
    world.say("oui")
    assert world.system.calls == [("shutdown_computer",)]


def test_misunderstood_step_stops_the_routine_and_says_where():
    world = ShortcutWorld([routine("Bizarre", ("truc bizarre",),
                                   ("monte le son", "zorglub bidule", "ouvre Spotify"))])
    response = world.say("truc bizarre")
    assert response.kind is ResponseKind.ERROR
    assert response.text.startswith("« Bizarre », étape 2 sur 3 : je n'ai pas compris « zorglub bidule »")
    assert world.system.calls == [("set_volume", 50)] and world.done == []


def test_question_inside_a_routine_stops_it_and_can_be_answered():
    world = ShortcutWorld([routine("Factures", ("mes factures",), ("trouve mes factures", "pause"))])
    response = world.say("mes factures")
    assert response.kind is ResponseKind.CHOICES
    assert response.text.startswith("« Factures », étape 1 sur 2 :")
    world.say("le premier")
    assert world.done and world.done[0][0] == "fichier"
    assert world.system.calls == []  # la suite n'est pas lancée


def test_steps_cannot_start_another_shortcut():
    world = ShortcutWorld([routine("A", ("routine a",), ("routine b",)),
                           routine("B", ("routine b",), ("routine a",))])
    response = world.say("routine a")
    assert response.kind is ResponseKind.ERROR and "routine b" in response.text


def test_willow_commands_inside_a_routine():
    world = ShortcutWorld([routine("Pause café", ("pause café",), ("Willow, pause", "coupe le son"))])
    response = world.say("pause café")
    assert response.app_command == "pause"
    assert world.system.calls == [("set_mute", True)]


def test_alias_with_choices_behaves_like_the_command():
    world = ShortcutWorld([routine("Factures", ("mes factures",), ("trouve mes factures",))])
    response = world.say("mes factures")
    assert response.kind is ResponseKind.CHOICES and not response.text.startswith("«")
