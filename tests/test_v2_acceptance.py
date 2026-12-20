"""Recette de la V2 : raccourcis perso (alias et routines).

Critère de fin (version 2.0.0) : on crée, modifie, teste et supprime alias et
routines depuis les réglages ; ils marchent à l'écrit et à la voix, en français
et en anglais.

Partie réglages : la vraie page et la vraie fenêtre d'édition, hors écran.
Partie voix : chaîne complète sans micro (Piper dit la phrase en mémoire, le
détecteur de parole et Whisper l'écoutent, Willow entier l'exécute).
"""

import pytest

from tests.test_shortcuts import routine
from tests.test_v1_acceptance import World
from tests.test_v15_acceptance import EN, FR, TOM, VoiceWorld
from tests.voice_helpers import needs_models
from willow.core import shortcuts
from willow.core.i18n import Translator
from willow.core.shortcut_check import ShortcutChecker
from willow.core.shortcuts import ShortcutBook, Step
from willow.plugins.base import ResponseKind
from willow.ui.panel.shortcut_dialog import ShortcutDialog
from willow.ui.panel.window import SettingsWindow


def with_shortcuts(world, items=()):
    world.settings = world.dispatcher.ctx.settings
    shortcuts.save(world.settings, list(items))
    world.dispatcher.shortcuts = ShortcutBook(world.settings)
    world.slept = []
    world.dispatcher._sleep = world.slept.append
    return world


def names(world):
    return [s.name for s in shortcuts.load(world.settings)]


# --- Réglages : créer, modifier, tester, supprimer --------------------------------


class DialogDriver:
    """Remplit la vraie fenêtre d'édition comme le ferait l'utilisateur."""

    def __init__(self, world, checker):
        self.world, self.checker = world, checker
        self.fill = None  # fonction(dialog) qui remplit les champs
        self.dialogs = []

    def __call__(self, shortcut):
        dialog = ShortcutDialog(Translator("fr"), self.checker,
                                shortcuts.load(self.world.settings), shortcut,
                                lambda _title, _text: True)
        self.dialogs.append(dialog)
        self.fill(dialog)
        return dialog.result_shortcut if dialog.try_save() else None


def type_steps(dialog, steps):
    for row in list(dialog.rows):
        dialog.remove_row(row)
    for step in steps:
        row = dialog.add_wait() if isinstance(step, int) else dialog.add_command()
        if isinstance(step, int):
            row.wait_box.setValue(step)
        else:
            row.command_edit.setText(step)


def test_settings_create_edit_test_delete(qapp):
    world = with_shortcuts(World())
    checker = ShortcutChecker(world.dispatcher)
    driver = DialogDriver(world, checker)
    window = SettingsWindow(world.settings, Translator("fr"), lambda: None,
                            ask_yes_no=lambda _title, _text: True,
                            shortcut_checker=checker, shortcut_editor=driver)
    page = window.shortcuts_page
    try:
        # Un alias…
        def alias(dialog):
            dialog.name_edit.setText("Jeu")
            dialog.phrases_edit.setPlainText("lance mon jeu\nstart my game")
            type_steps(dialog, ["ouvre Steam"])
        driver.fill = alias
        page.add_card.button.click()

        # … et une routine.
        def work(dialog):
            dialog.name_edit.setText("Mode travail")
            dialog.phrases_edit.setPlainText("mode travail\nwork mode")
            type_steps(dialog, ["ouvre Word", 3, "volume à 30", "zorglub"])
            assert not dialog.test_steps()  # « Tester » : la 4e étape n'est pas comprise
            assert dialog.rows[3].status.text().startswith("✗")
            assert world.done == []  # tester ne lance rien
            dialog.rows[3].command_edit.setText("ouvre Discord")
        driver.fill = work
        page.add_card.button.click()
        assert names(world) == ["Jeu", "Mode travail"]
        assert [c.titleLabel.text() for c in page.cards] == ["Jeu", "Mode travail"]

        assert world.say("lance mon jeu").kind is ResponseKind.SILENT
        assert world.say("start my game").kind is ResponseKind.SILENT
        world.say("mode travail")
        assert world.done == [("appli", "Steam"), ("appli", "Steam"),
                              ("appli", "Word"), ("appli", "Discord")]
        assert world.slept == [3] and world.system.volume == 30

        # Modifier : Discord passe avant Word, l'attente passe à 5 s.
        def reorder(dialog):
            dialog.move_row(dialog.rows[3], -1)
            dialog.move_row(dialog.rows[2], -1)
            dialog.move_row(dialog.rows[1], -1)
            dialog.move_row(dialog.rows[0], 1)
            dialog.rows[2].wait_box.setValue(5)
        driver.fill = reorder
        page.cards[1].edit_button.click()
        edited = shortcuts.load(world.settings)[1]
        assert edited.steps == (Step("ouvre Word"), Step("ouvre Discord"), Step(wait=5),
                                Step("volume à 30"))
        world.done.clear()
        world.say("work mode")
        assert world.done == [("appli", "Word"), ("appli", "Discord")] and world.slept[-1] == 5

        # Supprimer.
        page.cards[0].delete_button.click()
        assert names(world) == ["Mode travail"]
        world.done.clear()
        world.say("lance mon jeu")
        assert ("appli", "Steam") not in world.done
    finally:
        window.close()
        window.deleteLater()


def test_written_commands_fr_and_en():
    world = with_shortcuts(World())
    assert world.say("quand je dis mode musique, ouvre Spotify").kind is ResponseKind.CONFIRM
    world.say("oui")
    world.say("mode musique")
    assert world.done == [("appli", "Spotify")]
    world.dispatcher.ctx.translator = Translator("en")
    assert world.say("when I say music time then open Spotify").kind is ResponseKind.CONFIRM
    world.say("yes")
    assert "music time" in world.say("my shortcuts").text
    world.say("delete the shortcut music time")
    world.say("yes")
    assert names(world) == ["mode musique"]


# --- À la voix ---------------------------------------------------------------------

WORK = routine("Mode travail", ("mode travail", "work mode"),
               ("ouvre Word", 3, "volume à 30", "ouvre Discord"))


@pytest.fixture
def voice_world():
    return with_shortcuts(VoiceWorld(), [WORK])


@needs_models
@pytest.mark.parametrize("spoken, voice", [("Mode travail.", FR), ("Mode travail.", TOM),
                                           ("Work mode.", EN)])
def test_routine_by_voice(voice_world, spoken, voice):
    heard, response = voice_world.speak(spoken, voice)
    assert voice_world.done == [("appli", "Word"), ("appli", "Discord")], heard
    assert voice_world.system.volume == 30 and voice_world.slept == [3]


@needs_models
@pytest.mark.parametrize("create, yes, use, voice", [
    ("Quand je dis mode musique, ouvre Spotify.", "Oui.", "Mode musique.", FR),
    ("Si je dis mode musique, ouvre Spotify.", "Oui.", "Mode musique.", TOM),
    ("When I say music time, open Spotify.", "Yes.", "Music time.", EN),
])
def test_alias_created_and_used_by_voice(voice_world, create, yes, use, voice):
    heard, question = voice_world.speak(create, voice)
    assert question.kind is ResponseKind.CONFIRM, heard
    voice_world.answer(yes, voice, question)
    assert len(shortcuts.load(voice_world.settings)) == 2, heard
    heard, _ = voice_world.speak(use, voice)
    assert voice_world.done == [("appli", "Spotify")], heard


@needs_models
@pytest.mark.parametrize("spoken, voice", [("Mes raccourcis.", FR), ("My shortcuts.", EN)])
def test_list_by_voice(voice_world, spoken, voice):
    heard, response = voice_world.speak(spoken, voice)
    assert response.kind is ResponseKind.ANSWER and "mode travail" in response.text, heard


@needs_models
@pytest.mark.parametrize("spoken, yes, voice", [
    ("Supprime le raccourci mode travail.", "Oui.", FR),
    ("Efface le raccourci mode travail.", "Oui.", TOM),
    ("Delete the shortcut work mode.", "Yes.", EN),
])
def test_delete_by_voice(voice_world, spoken, yes, voice):
    heard, question = voice_world.speak(spoken, voice)
    assert question.kind is ResponseKind.CONFIRM, heard
    # Un mot mal entendu (« Et face le raccourci mode de travail ») peut ajouter
    # une étape : « Tu voulais dire… ? » ou « Lequel veux-tu supprimer ? ».
    # On répond comme un humain ; la suppression reste toujours confirmée.
    for _ in range(3):
        if question.kind is ResponseKind.CONFIRM:
            _, question = voice_world.answer(yes, voice, question)
        elif question.kind is ResponseKind.CHOICES:
            _, question = voice_world.answer(spoken.split("raccourci ")[-1].split("shortcut ")[-1],
                                             voice, question)
        else:
            break
    assert shortcuts.load(voice_world.settings) == [], heard
