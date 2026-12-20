"""V2 étape 4 : éditeur des raccourcis perso dans le panneau (hors écran)."""

import pytest

from tests.test_shortcut_dispatch import GAME, WORK, ShortcutWorld
from tests.test_shortcuts import routine
from willow.core import shortcuts
from willow.core.i18n import Translator
from willow.core.shortcut_check import ShortcutChecker
from willow.core.shortcuts import Shortcut, Step
from willow.ui.panel.shortcut_dialog import ShortcutDialog
from willow.ui.panel.shortcuts_page import ShortcutsPage, summary
from willow.ui.panel.window import SettingsWindow

FR = Translator("fr")


@pytest.fixture
def world():
    return ShortcutWorld([GAME, WORK])


@pytest.fixture
def checker(world):
    return ShortcutChecker(world.dispatcher)


# --- Vérificateur -------------------------------------------------------------------


def test_step_check_shows_what_willow_understands(checker):
    check = checker.step("ouvre steam")
    assert check.ok and not check.confirm
    assert check.understood_as.lower() == "ouvre steam"
    assert checker.step("éteins le pc").confirm
    assert not checker.step("fais-moi un café au lait").ok


def test_step_cannot_be_another_shortcut(checker):
    check = checker.step("mode travail")
    assert not check.ok and check.nested


def test_step_check_runs_nothing(world, checker):
    for command in ("ouvre Steam", "éteins le pc", "volume à 10"):
        checker.step(command)
    assert world.done == [] and world.system.volume == 40


def test_conflict_and_dialog_words(checker):
    assert checker.conflict("ouvre Spotify")
    assert checker.conflict("lance mon jeu") == "lance mon jeu"  # « lance {app} »
    assert checker.conflict("mode cinéma") is None
    assert checker.is_dialog_word("oui") and checker.is_dialog_word("Oui !")
    assert not checker.is_dialog_word("mode cinéma")


def test_parse_result_gives_matched_phrase(world):
    result = world.dispatcher.brain.parse("Willow, monte le son")
    assert result.understood and result.matched


# --- Fenêtre d'édition --------------------------------------------------------------


def make_dialog(qapp, world, checker, shortcut=None, answers=None):
    asked = []

    def ask(title, text):
        asked.append(text)
        return answers.pop(0) if answers else True

    dialog = ShortcutDialog(FR, checker, shortcuts.load(world.settings), shortcut, ask)
    dialog.asked = asked
    return dialog


def fill(dialog, name, phrases, commands):
    dialog.name_edit.setText(name)
    dialog.phrases_edit.setPlainText("\n".join(phrases))
    for row in list(dialog.rows):
        dialog.remove_row(row)
    for command in commands:
        row = dialog.add_wait() if isinstance(command, int) else dialog.add_command()
        if isinstance(command, int):
            row.wait_box.setValue(command)
        else:
            row.command_edit.setText(command)


def test_new_dialog_saves_a_routine(qapp, world, checker):
    dialog = make_dialog(qapp, world, checker)
    fill(dialog, "Soirée", ["mode soirée", "", "  movie night "], ["ouvre Netflix", 5, "volume à 20"])
    assert dialog.try_save()
    made = dialog.result_shortcut
    assert made.name == "Soirée"
    assert made.phrases == ("mode soirée", "movie night")
    assert made.steps == (Step("ouvre Netflix"), Step(wait=5), Step("volume à 20"))
    assert dialog.asked == []  # aucune phrase ne cache une commande de Willow
    assert world.done == []  # rien n'a été lancé


def test_edit_dialog_keeps_id_and_own_phrases(qapp, world, checker):
    dialog = make_dialog(qapp, world, checker, WORK)
    assert dialog.name_edit.text() == "Mode travail"
    assert [r.is_wait for r in dialog.rows] == [False, True, False, False]
    dialog.name_edit.setText("Boulot")
    assert dialog.try_save()  # ses propres phrases ne sont pas « déjà prises »
    assert dialog.result_shortcut.id == WORK.id
    assert dialog.result_shortcut.phrases == WORK.phrases


def test_test_button_marks_each_step(qapp, world, checker):
    dialog = make_dialog(qapp, world, checker)
    fill(dialog, "X", ["truc"], ["ouvre Steam", 3, "éteins le pc", "zorglub", "lance mon jeu", ""])
    assert not dialog.test_steps()
    statuses = [r.status.text() for r in dialog.rows]
    assert statuses[0].startswith("✓") and "Steam" in statuses[0]
    assert statuses[1] == ""  # une attente n'a rien à tester
    assert "confirmation" in statuses[2]
    assert statuses[3].startswith("✗")
    assert "raccourcis" in statuses[4]
    assert statuses[5].startswith("✗")
    assert "Rien n'a été lancé" in dialog.message.text()
    dialog.rows[3].command_edit.setText("ouvre Discord")
    assert dialog.rows[3].status.text() == ""  # modifier une étape efface son résultat


@pytest.mark.parametrize("name, phrases, commands, expected", [
    ("", ["mode x"], ["ouvre Steam"], "nom"),
    ("X", [], ["ouvre Steam"], "phrases"),
    ("X", ["oui"], ["ouvre Steam"], "« oui »"),
    ("X", ["Laisse tomber"], ["ouvre Steam"], "« oui »"),
    ("X", ["lance mon jeu"], ["ouvre Steam"], "autre raccourci"),
    ("X", ["mode x"], [5], "au moins une commande"),
    ("X", ["mode x"], [60, 60, 1, "ouvre Steam"], "2 minutes"),
])
def test_invalid_shortcut_is_refused_with_reason(qapp, world, checker, name, phrases, commands,
                                                  expected):
    dialog = make_dialog(qapp, world, checker)
    fill(dialog, name, phrases, commands)
    assert not dialog.try_save()
    assert dialog.result_shortcut is None
    assert expected in dialog.message.text()


def test_misunderstood_step_blocks_saving(qapp, world, checker):
    dialog = make_dialog(qapp, world, checker)
    fill(dialog, "X", ["mode x"], ["zorglub le machin"])
    assert not dialog.try_save()
    assert "✗" in dialog.message.text()


def test_phrase_hiding_a_willow_command_asks_first(qapp, world, checker):
    dialog = make_dialog(qapp, world, checker, answers=[False])
    fill(dialog, "Musique", ["ouvre Spotify"], ["ouvre Deezer"])
    assert not dialog.try_save()
    assert "passera avant" in dialog.asked[0]
    dialog = make_dialog(qapp, world, checker, answers=[True])
    fill(dialog, "Musique", ["ouvre Spotify"], ["ouvre Deezer"])
    assert dialog.try_save()


def test_steps_move_and_remove(qapp, world, checker):
    dialog = make_dialog(qapp, world, checker)
    fill(dialog, "X", ["mode x"], ["ouvre Word", 4, "ouvre Discord"])
    first, wait, last = dialog.rows
    assert not first.up_button.isEnabled() and not last.down_button.isEnabled()
    dialog.move_row(last, -1)
    dialog.move_row(first, -1)  # déjà en haut : rien ne bouge
    assert dialog.rows == [first, last, wait]
    last.remove_button.click()
    assert dialog.rows == [first, wait]
    wait.up_button.click()
    assert dialog.rows == [wait, first]


def test_step_limit(qapp, world, checker):
    dialog = make_dialog(qapp, world, checker)
    for _ in range(shortcuts.MAX_STEPS + 3):
        dialog.add_command()
    assert len(dialog.rows) == shortcuts.MAX_STEPS
    assert not dialog.add_command_button.isEnabled()


# --- Page du panneau ----------------------------------------------------------------


class FakeEditor:
    def __init__(self, results):
        self.results = list(results)
        self.opened = []

    def __call__(self, shortcut):
        self.opened.append(shortcut)
        return self.results.pop(0)


def make_page(qapp, world, checker, editor=None, answers=None):
    asked = []

    def ask(title, text):
        asked.append(text)
        return answers.pop(0) if answers else True

    page = ShortcutsPage(world.settings, FR, checker, ask, editor or FakeEditor([]))
    page.asked = asked
    return page


def test_page_lists_shortcuts(qapp, world, checker):
    page = make_page(qapp, world, checker)
    assert [c.titleLabel.text() for c in page.cards] == ["Mon jeu", "Mode travail"]
    assert summary(FR, GAME) == "« lance mon jeu », « start my game » → ouvre Steam"
    assert "4 étapes" in summary(FR, WORK)


def test_page_add_edit_delete(qapp, world, checker):
    new = routine("Soirée", ("mode soirée",), ("ouvre Netflix",))
    editor = FakeEditor([new, None])
    page = make_page(qapp, world, checker, editor, answers=[False, True])
    page.add_card.button.click()
    assert [s.name for s in shortcuts.load(world.settings)] == ["Mon jeu", "Mode travail", "Soirée"]
    assert world.dispatcher.handle("mode soirée") is not None
    assert world.done  # en service tout de suite (Netflix : appli ou site)

    page.cards[0].edit_button.click()  # fenêtre fermée sans enregistrer
    assert editor.opened[-1].id == GAME.id
    assert len(shortcuts.load(world.settings)) == 3

    page.cards[0].delete_button.click()  # « non »
    assert len(shortcuts.load(world.settings)) == 3
    page.cards[0].delete_button.click()  # « oui »
    assert [s.name for s in shortcuts.load(world.settings)] == ["Mode travail", "Soirée"]
    assert "Mon jeu" in page.asked[0]
    assert [c.titleLabel.text() for c in page.cards] == ["Mode travail", "Soirée"]


def test_page_edit_replaces_in_place(qapp, world, checker):
    edited = Shortcut("Jeu", ("lance mon jeu",), (Step("ouvre Discord"),), GAME.id)
    page = make_page(qapp, world, checker, FakeEditor([edited]))
    page.edit_shortcut(GAME.id)
    items = shortcuts.load(world.settings)
    assert [s.name for s in items] == ["Jeu", "Mode travail"]
    assert items[0].steps == (Step("ouvre Discord"),)


def test_page_follows_changes_made_elsewhere(qapp, world, checker):
    page = make_page(qapp, world, checker)
    shortcuts.save(world.settings, [WORK])
    qapp.processEvents()
    assert [c.titleLabel.text() for c in page.cards] == ["Mode travail"]
    shortcuts.save(world.settings, [])
    qapp.processEvents()
    assert page.cards == []


def test_page_change_from_another_thread_is_safe(qapp, world, checker):
    import threading

    page = make_page(qapp, world, checker)
    worker = threading.Thread(target=shortcuts.save, args=(world.settings, [GAME]))
    worker.start()
    worker.join()
    qapp.processEvents()
    assert [c.titleLabel.text() for c in page.cards] == ["Mon jeu"]


def test_deleted_page_ignores_changes(qapp, world, checker):
    page = make_page(qapp, world, checker)
    page.deleteLater()
    qapp.processEvents()
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    shortcuts.save(world.settings, [GAME])  # ne doit pas planter
    qapp.processEvents()


def test_settings_window_has_shortcuts_section(qapp, world, checker):
    window = SettingsWindow(world.settings, FR, lambda: None, shortcut_checker=checker)
    try:
        window.show_page("shortcuts")
        assert window.current_page_name() == "shortcuts"
        assert len(window.shortcuts_page.cards) == 2
    finally:
        window.close()
        window.deleteLater()


def test_standalone_checker_works(qapp, world):
    checker = ShortcutChecker.standalone(world.settings, FR)
    assert checker.step("ouvre Steam").ok
