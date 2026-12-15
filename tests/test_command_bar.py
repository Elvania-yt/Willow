import pytest
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtTest import QTest

from willow.core.i18n import Translator
from willow.ui.command_bar import CommandBar, TaskbarEdge, bar_position, taskbar_edge

SCREEN = QRect(0, 0, 1920, 1080)
SIZE = QSize(440, 60)


@pytest.mark.parametrize(
    "available, edge, expected",
    [
        # Barre des tâches en bas (48 px) : bulle en bas à droite.
        (QRect(0, 0, 1920, 1032), TaskbarEdge.BOTTOM, QPoint(1920 - 440 - 12, 1032 - 60 - 12)),
        # En haut : en haut à droite, sous la barre.
        (QRect(0, 48, 1920, 1032), TaskbarEdge.TOP, QPoint(1920 - 440 - 12, 48 + 12)),
        # À gauche : en bas à gauche, à côté de la barre.
        (QRect(60, 0, 1860, 1080), TaskbarEdge.LEFT, QPoint(60 + 12, 1080 - 60 - 12)),
        # À droite : en bas à droite, à côté de la barre.
        (QRect(0, 0, 1860, 1080), TaskbarEdge.RIGHT, QPoint(1860 - 440 - 12, 1080 - 60 - 12)),
        # Barre masquée automatiquement : coin bas droit de l'écran.
        (QRect(0, 0, 1920, 1080), TaskbarEdge.BOTTOM, QPoint(1920 - 440 - 12, 1080 - 60 - 12)),
    ],
)
def test_position_follows_taskbar(available, edge, expected):
    assert taskbar_edge(SCREEN, available) is edge
    assert bar_position(SCREEN, available, SIZE) == expected


def test_position_on_second_screen():
    screen = QRect(1920, 0, 2560, 1440)
    available = QRect(1920, 0, 2560, 1392)
    pos = bar_position(screen, available, SIZE)
    assert pos == QPoint(1920 + 2560 - 440 - 12, 1392 - 60 - 12)
    assert screen.contains(QRect(pos, SIZE))


@pytest.fixture
def bar(qapp):
    widget = CommandBar(Translator("fr"))
    widget.open()
    yield widget
    widget.hide()
    widget.deleteLater()


def test_submit_emits_trimmed_text_and_clears(bar):
    sent = []
    bar.submitted.connect(sent.append)
    QTest.keyClicks(bar.edit, "  ouvre spotify  ")
    QTest.keyClick(bar.edit, Qt.Key.Key_Return)
    assert sent == ["ouvre spotify"]
    assert bar.edit.text() == ""


def test_empty_text_is_not_sent(bar):
    sent = []
    bar.submitted.connect(sent.append)
    QTest.keyClicks(bar.edit, "   ")
    QTest.keyClick(bar.edit, Qt.Key.Key_Return)
    assert sent == []


def test_no_second_command_while_busy(bar):
    sent = []
    bar.submitted.connect(sent.append)
    QTest.keyClicks(bar.edit, "un")
    QTest.keyClick(bar.edit, Qt.Key.Key_Return)
    QTest.keyClicks(bar.edit, "deux")  # lecture seule pendant le traitement
    QTest.keyClick(bar.edit, Qt.Key.Key_Return)
    assert sent == ["un"]
    bar.show_answer("fini")
    QTest.keyClicks(bar.edit, "trois")
    QTest.keyClick(bar.edit, Qt.Key.Key_Return)
    assert sent == ["un", "trois"]


def test_history_with_arrows(bar):
    for text in ("premier", "second"):
        QTest.keyClicks(bar.edit, text)
        QTest.keyClick(bar.edit, Qt.Key.Key_Return)
        bar.clear_response()
    QTest.keyClick(bar.edit, Qt.Key.Key_Up)
    assert bar.edit.text() == "second"
    QTest.keyClick(bar.edit, Qt.Key.Key_Up)
    assert bar.edit.text() == "premier"
    QTest.keyClick(bar.edit, Qt.Key.Key_Up)
    assert bar.edit.text() == "premier"
    QTest.keyClick(bar.edit, Qt.Key.Key_Down)
    QTest.keyClick(bar.edit, Qt.Key.Key_Down)
    assert bar.edit.text() == ""


def test_escape_hides(bar):
    assert bar.isVisible()
    QTest.keyClick(bar, Qt.Key.Key_Escape)
    assert not bar.isVisible()


def test_answer_and_error_are_shown(bar):
    bar.show_answer("Il est 18 h.")
    assert bar.response.isVisible()
    assert bar.response.text() == "Il est 18 h."
    bar.show_error("Oups")
    assert bar.response.text() == "Oups"
    bar.clear_response()
    assert not bar.response.isVisible()


def test_confirmation_buttons(bar):
    answers = []
    bar.confirmed.connect(answers.append)
    bar.show_confirmation("Éteindre l'ordinateur ?")
    from willow.ui.fluent import PrimaryPushButton, PushButton

    yes = bar.buttons.findChild(PrimaryPushButton)
    no = [b for b in bar.buttons.findChildren(PushButton) if not isinstance(b, PrimaryPushButton)][0]
    QTest.mouseClick(no, Qt.MouseButton.LeftButton)
    # Un second clic (double clic, autre bouton) ne doit rien envoyer de plus.
    QTest.mouseClick(yes, Qt.MouseButton.LeftButton)
    assert answers == [False]
    assert bar.edit.isReadOnly()  # en attente de la suite

    bar.show_confirmation("Encore ?")
    yes = bar.buttons.findChild(PrimaryPushButton)
    QTest.mouseClick(yes, Qt.MouseButton.LeftButton)
    assert answers == [False, True]


def test_closing_bar_emits_closed(bar):
    closed = []
    bar.closed.connect(lambda: closed.append(True))
    bar.hide()
    assert closed == [True]


def test_choices_buttons(bar):
    picked = []
    bar.choice_selected.connect(picked.append)
    bar.show_choices("Lequel ?", ["Word", "WordPad"])
    from willow.ui.fluent import PushButton

    buttons = bar.buttons.findChildren(PushButton)
    assert [b.text() for b in buttons] == ["1. Word", "2. WordPad"]
    QTest.mouseClick(buttons[1], Qt.MouseButton.LeftButton)
    assert picked == [1]


def test_reopen_starts_clean(bar):
    QTest.keyClicks(bar.edit, "brouillon")
    bar.show_error("erreur")
    bar.hide()
    bar.open()
    assert bar.edit.text() == ""
    assert not bar.response.isVisible()
