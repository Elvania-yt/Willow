"""Page Compte et assistant (V4, étape 4) : de vrais clics, un faux Supabase."""

import uuid

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtTest import QTest

from tests.cloud_fakes import CODE
from tests.test_sync import EMAIL, World, shortcut
from willow import app as app_module
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.ui import account
from willow.ui.panel.window import SettingsWindow


@pytest.fixture
def world(tmp_path, qapp):
    world = World(tmp_path, qapp)
    world.windows = []
    yield world
    for window in world.windows:
        window.close()
        window.deleteLater()
    for pc in world.pcs:
        pc.service.stop()


def open_page(world, pc, language="fr"):
    window = SettingsWindow(pc.settings, Translator(language), lambda: None, account=pc.service)
    world.windows.append(window)
    window.show_page("account")
    window.show()
    world.qapp.processEvents()
    return window.account_page


def sign_in(pc, page):
    page.email_card.edit.setText(EMAIL)
    page.email_card.button.click()
    pc.wait(lambda: page.view_name == "code")
    assert EMAIL in page.code_card.contentLabel.text()
    page.code_card.edit.setText(CODE)
    page.code_card.button.click()
    pc.wait(lambda: page.view_name == "connected" and not pc.service.syncing)


def test_no_page_without_online_account(qapp):
    window = SettingsWindow(Settings.load(settings_path()), Translator("fr"), lambda: None)
    assert window.account_page is None
    window.show_page("account")
    assert window.current_page_name() == "general"
    window.deleteLater()


def test_two_pcs_from_sign_in_to_deletion(world):
    """Critère de fin de la V4, par la page des réglages."""
    a, b = world.pc("a"), world.pc("b")
    page_a, page_b = open_page(world, a), open_page(world, b)
    assert world.server.calls == []  # ouvrir la page n'envoie rien
    a.settings.set("shortcuts.items", [shortcut("jeu", "mon jeu")])
    sign_in(a, page_a)
    assert EMAIL in page_a.sync_card.titleLabel.text()
    assert "Dernière synchronisation" in page_a.sync_card.contentLabel.text()
    sign_in(b, page_b)
    assert b.names() == ["jeu"]

    a.settings.set("voice.speed", 120)
    for pc, page in ((a, page_a), (b, page_b)):
        world.now[0] += 60
        page.sync_card.button.click()
        assert not page.sync_card.button.isEnabled()
        pc.wait(lambda: not pc.service.syncing)
    assert b.settings.get("voice.speed") == 120

    page_b.sign_out_card.button.click()
    b.wait(lambda: page_b.view_name == "email")
    assert world.server.rows and b.settings.get("voice.speed") == 120

    page_a.delete_card.button.click()
    assert a.service.state == account.SIGNED_IN and world.server.users  # un clic : rien
    assert "pour de bon" in page_a.delete_card.contentLabel.text()
    page_a.delete_card.button.click()
    a.wait(lambda: page_a.view_name == "email")
    assert world.server.users == {} and world.server.rows == {}


def test_leaving_the_page_disarms_the_deletion(world):
    a = world.pc("a").sign_in()
    page = open_page(world, a)
    page.delete_card.button.click()
    window = page.window()
    window.show_page("help")
    a.wait(lambda: not page.isVisible())
    window.show_page("account")
    page.delete_card.button.click()
    assert a.service.state == account.SIGNED_IN and world.server.users
    assert page.delete_card.button.text() == "Supprimer pour de bon"


def test_errors_are_shown_and_can_be_retried(world):
    a = world.pc("a")
    page = open_page(world, a, "en")
    page.email_card.edit.setText("not an address")
    page.email_card.button.click()
    a.wait(lambda: "isn't valid" in page.email_card.contentLabel.text())
    world.server.online = False
    page.email_card.edit.setText(EMAIL)
    page.email_card.button.click()
    assert not page.email_card.button.isEnabled()
    a.wait(lambda: "can't be reached" in page.email_card.contentLabel.text())
    assert page.email_card.edit.text() == EMAIL  # pas à retaper
    world.server.online = True
    QTest.keyClick(page.email_card.edit, Qt.Key.Key_Return)
    a.wait(lambda: page.view_name == "code")
    page.code_card.edit.setText("999999")
    QTest.keyClick(page.code_card.edit, Qt.Key.Key_Return)
    a.wait(lambda: "wrong" in page.code_card.contentLabel.text())
    page.back_card.button.click()
    assert page.view_name == "email" and page.email_card.button.isEnabled()


def test_empty_field_sends_nothing(world):
    page = open_page(world, world.pc("a"))
    page.email_card.button.click()
    assert world.server.calls == []


def test_offline_sync_is_explained(world):
    a = world.pc("a").sign_in()
    page = open_page(world, a)
    world.server.online = False
    page.sync_card.button.click()
    a.wait(lambda: "injoignable" in page.sync_card.contentLabel.text())
    assert page.sync_card.button.isEnabled()


def test_closed_panel_does_not_break_the_service(world):
    a = world.pc("a")
    page = open_page(world, a)
    window = world.windows.pop()
    window.close()
    window.deleteLater()
    world.qapp.processEvents()
    a.sign_in()
    assert page is not None and a.service.state == account.SIGNED_IN


@pytest.mark.parametrize("known", [True, False])
def test_first_run_leads_to_the_account_page(world, qapp, monkeypatch, known):
    pc = world.pc("a")
    if known:
        monkeypatch.setattr(app_module, "AccountService", lambda s, **kw: pc.service)
    settings = Settings.load(settings_path())
    settings.set("general.hotkey", "ctrl+alt+shift+f21")
    settings.set("general.language", "fr")
    willow = app_module.WillowApp([])
    willow.qt_app, willow.settings = qapp, settings
    willow.setup(f"WillowTest-{uuid.uuid4().hex[:8]}")
    try:
        willow.show_first_run()
        dialog = willow.first_run
        assert dialog.account_button.isVisible() is known
        if known:
            dialog.language.setCurrentIndex(1)  # les choix faits sont gardés
            dialog.account_button.click()
            assert settings.get("general.first_run_done")
            assert settings.get("general.language") == "fr"
            assert not dialog.isVisible()
            assert willow.panel.current_page_name() == "account"
        else:
            willow.open_settings("account")
            assert willow.panel.current_page_name() == "general"
    finally:
        willow.shutdown()


@pytest.fixture
def windows_font(qapp):
    """La police de Windows : hors écran, Qt n'en a aucune et mesurerait des carrés."""
    font = QFontDatabase.addApplicationFont("C:/Windows/Fonts/segoeui.ttf")
    assert font >= 0
    yield
    QFontDatabase.removeApplicationFont(font)


@pytest.mark.parametrize("language", ["fr", "en"])
def test_no_text_is_cut(windows_font, world, language):
    """Chaque description tient en deux lignes, fenêtre à sa taille de départ."""
    a = world.pc("a")
    page = open_page(world, a, language)
    tr = Translator(language).tr
    errors = [tr(f"account.error.{k}") for k in ("offline", "signed_out", "too_many", "email",
                                                "not_sent", "code", "delete", "unexpected")]

    def check(card, texts):
        label = card.contentLabel
        a.wait(lambda: label.width() > 300)  # mise en page faite
        for text in texts:
            needed = label.fontMetrics().boundingRect(
                0, 0, label.width(), 1000, Qt.TextFlag.TextWordWrap, text).height()
            assert needed <= label.height(), text

    check(page.email_card, [tr("panel.account.sign_in.desc"), *errors])
    a.service.request_code(EMAIL)
    a.wait(lambda: page.view_name == "code")
    check(page.code_card, [tr("panel.account.code.desc", email=EMAIL), *errors])
    check(page.back_card, [tr("panel.account.no_code.desc")])
    a.service.verify_code(CODE)
    a.wait(lambda: page.view_name == "connected" and not a.service.syncing)
    check(page.sync_card, errors)
    page.delete_card.button.click()
    check(page.delete_card, [tr("panel.account.delete.desc.again")])
