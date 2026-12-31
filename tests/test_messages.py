"""Envoyer un message : phrase, contacts, vérifications avant l'envoi, page du panneau.
Sur un faux Signal : aucune messagerie n'est ouverte, lue ni utilisée."""

import json
import logging

import pytest

from tests.test_v1_acceptance import World
from willow.core import contacts, sync
from willow.core.contacts import Contact
from willow.core.history import History
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.plugins.base import ResponseKind
from willow.plugins.messages import understand
from willow.services.messenger import FIELD_CLASS, HEADER_CLASS, SignalMessenger
from willow.services.ui_automation import Control
from willow.services.window_control import AppWindow
from willow.ui.panel.contacts_page import ContactDialog, ContactsPage

PAUL = Contact("Paul", "+33612345678")
LEA = Contact("Léa", "+33687654321", title="Léa Martin")
JEAN = Contact("Jean Marc", "+33611111111")
PEOPLE = [PAUL, LEA, JEAN]


@pytest.mark.parametrize("rest, text, contact, app", [
    ("j'arrive dans dix minutes à Paul sur Signal", "j'arrive dans dix minutes", PAUL, "signal"),
    ("j'arrive à Paul", "j'arrive", PAUL, None),
    ("le cadeau est à la maison à Paul", "le cadeau est à la maison", PAUL, None),
    ("je suis avec Léa à Paul", "je suis avec Léa", PAUL, None),
    ("donne ça à Léa à Paul en utilisant Signal", "donne ça à Léa", PAUL, "signal"),
    ("à Paul : j'arrive", "j'arrive", PAUL, None),
    ("à Paul sur Signal que j'arrive à midi", "j'arrive à midi", PAUL, "signal"),
    ("à Jean Marc on mange à Paris", "on mange à Paris", JEAN, None),
    ("j'arrive à jean-marc", "j'arrive", JEAN, None),
    ("I'm on my way to Paul with Signal", "I'm on my way", PAUL, "signal"),
    ("to Paul saying hello", "hello", PAUL, None),
    ("coucou à Pol", "coucou", None, None),  # trop loin : on ne devine pas
    ("coucou à Paule", "coucou", PAUL, None),
    ("j'arrive à la gare", "j'arrive à la gare", None, None),
    ("coucou à Paul sur WhatsApp", "coucou", PAUL, "whatsapp"),
    ("à Paul", "", PAUL, None),
])
def test_understand(rest, text, contact, app):
    found_text, found, found_app = understand(rest, PEOPLE)
    assert (found, found_app) == (contact, app)
    if contact is not None:
        assert found_text == text


def test_two_names_as_close_are_not_guessed():
    twins = [Contact("Marie A", "+33600000001"), Contact("Marie B", "+33600000002")]
    assert understand("coucou à Marie", twins)[1] is None


class FakeSignal:
    """Une fenêtre Signal : conversation ouverte, champ, bouton d'envoi."""

    def __init__(self):
        self.running, self.title, self.value = True, "Quelqu'un d'autre", ""
        self.links, self.sent, self.now = [], [], 0.0
        self.titles = {PAUL.number: "Paul", LEA.number: "Léa Martin"}
        self.writable, self.has_button, self.sends, self.switch_to = True, True, True, None
        self.lose_letters = False

    def open(self, link):
        self.links.append(link)
        self.title = self.titles.get(link.rsplit("/", 1)[1], self.title)

    def pause(self, seconds):
        self.now += seconds

    def list_windows(self, include_minimized=True):
        return [AppWindow(3, "signal.exe", ("Signal",))] if self.running else []

    def controls(self, handle, *kinds):
        found = [Control("button", self.title + " Vérifié", invokable=True,
                         class_name=HEADER_CLASS, element="titre"),
                 Control("edit", "Rechercher", writable=True, class_name="search"),
                 Control("edit", "", writable=self.writable, class_name=FIELD_CLASS)]
        if self.value and self.has_button:
            found.append(Control("button", "Envoyer un message", invokable=True, element="envoi"))
        return found

    def texts(self, control):
        return [self.title, "Vérifié"]

    def read(self, control):
        return self.value

    def write(self, control, text):
        self.value = text[:-1] if self.lose_letters else text
        if self.switch_to and text:
            self.title = self.switch_to

    def invoke(self, control):
        assert control.element == "envoi"
        if self.sends:
            self.sent.append((self.title, self.value))
            self.value = ""


@pytest.fixture
def world(monkeypatch):
    world = World()
    ctx = world.dispatcher.ctx
    contacts.save(ctx.settings, PEOPLE)
    ctx.history = History(ctx.settings)
    world.signal = FakeSignal()
    monkeypatch.setattr(ctx, "pause", world.signal.pause)
    ctx.plugin("messages")._messenger = SignalMessenger(
        world.signal, world.signal, world.signal.open, clock=lambda: world.signal.now)
    return world


@pytest.mark.parametrize("said, sent", [
    ("envoie j'arrive dans dix minutes à Paul sur Signal", ("Paul", "j'arrive dans dix minutes")),
    ("Willow, envoie un message à Léa : la porte est ouverte", ("Léa Martin", "la porte est ouverte")),
    ("send I'm on my way to Paul", ("Paul", "I'm on my way")),
    ("envoie mange puis dors à Paul", ("Paul", "mange puis dors")),
])
def test_message_is_sent_after_a_yes(world, said, sent):
    question = world.say(said)
    assert question.kind is ResponseKind.CONFIRM and sent[1] in question.text
    assert world.signal.links == [] and world.signal.sent == []  # rien avant le « oui »
    assert world.say("oui").kind is ResponseKind.SILENT
    assert world.signal.sent == [sent]


@pytest.mark.parametrize("reply", ["non", "laisse tomber", "quelle heure est-il"])
def test_nothing_happens_without_a_yes(world, reply):
    world.say("envoie j'arrive à Paul")
    world.say(reply)
    world.say("oui")
    assert world.signal.links == [] and world.signal.sent == []


@pytest.mark.parametrize("trouble, message", [
    ({"titles": {}}, "pas reconnu la conversation"),
    ({"titles": {PAUL.number: "Paul Martin"}}, "pas reconnu la conversation"),  # nom exact
    ({"running": False}, "pas reconnu la conversation"),
    ({"value": "un brouillon"}, "brouillon"),
    ({"writable": False}, "pas reconnu la conversation"),
    ({"lose_letters": True}, "pas réussi à écrire"),
    ({"has_button": False}, "bouton d'envoi"),
    ({"switch_to": "Léa Martin"}, "Rien n'a été envoyé"),  # autre conversation au dernier moment
])
def test_when_in_doubt_nothing_is_sent(world, trouble, message):
    for name, value in trouble.items():
        setattr(world.signal, name, value)
    world.say("envoie j'arrive à Paul")
    response = world.say("oui")
    assert response.kind is ResponseKind.ERROR and message in response.text
    assert world.signal.sent == []


def test_draft_is_left_untouched(world):
    world.signal.value = "un brouillon"
    world.say("envoie j'arrive à Paul")
    world.say("oui")
    assert world.signal.value == "un brouillon"


def test_unsent_text_is_removed(world):
    world.signal.has_button = False
    world.say("envoie j'arrive à Paul")
    world.say("oui")
    assert world.signal.value == ""


def test_says_when_not_sure_it_left(world):
    world.signal.sends = False
    world.say("envoie j'arrive à Paul")
    assert "pas sûr" in world.say("oui").text


@pytest.mark.parametrize("step, message", [
    ("write", "Rien n'a été envoyé"), ("invoke", "pas sûr"),
])
def test_signal_closed_on_the_way(world, monkeypatch, step, message):
    def closed(*args):
        raise OSError("fenêtre fermée")

    monkeypatch.setattr(world.signal, step, closed)
    world.say("envoie j'arrive à Paul")
    assert message in world.say("oui").text


def test_signal_missing(world):
    def missing(link):
        raise OSError("absent")

    world.dispatcher.ctx.plugin("messages")._messenger._open = missing
    world.say("envoie j'arrive à Paul")
    assert "ouvrir Signal" in world.say("oui").text


@pytest.mark.parametrize("said, message", [
    ("envoie coucou à Zoé", "Je ne trouve pas"),
    ("envoie coucou à Paul sur WhatsApp", "que par Signal"),
    ("envoie un message à Paul", "Que dois-je écrire"),
])
def test_incomplete_requests(world, said, message):
    assert message in world.say(said).text and not world.dispatcher.has_pending


def test_without_contacts_it_explains(world):
    contacts.save(world.dispatcher.ctx.settings, [])
    assert "section Contacts" in world.say("envoie coucou à Paul").text


def test_nothing_personal_is_recorded(world, caplog):
    caplog.set_level(logging.DEBUG)
    world.say("envoie motsecretxyz à Paul")
    world.say("oui")
    world.signal.titles = {}
    world.signal.title = "Autre"
    world.say("envoie motsecretxyz à Paul")
    world.say("oui")
    assert set(world.dispatcher.ctx.history.commands()) == {("", "messages.send")}
    for secret in ("motsecretxyz", "Paul", "612345678"):
        assert secret not in caplog.text


# --- Contacts ----------------------------------------------------------------------------


def test_contacts_never_leave_this_pc():
    assert contacts.SETTING not in sync.SYNCED


def test_broken_contacts_are_ignored():
    settings = Settings.load(settings_path())
    settings.set(contacts.SETTING, [
        {"name": "Paul", "number": "+33 6 12 34 56 78"}, {"name": 3}, {"name": "X", "number": "06"},
        {"name": "PAUL", "number": "+33612345679"}])
    assert [(c.name, c.number) for c in contacts.load(settings)] == [("Paul", "+33612345678")]


def test_unreadable_contacts_are_not_logged(caplog):
    settings = Settings.load(settings_path())
    settings.set("general.first_run_done", True)
    path = settings_path()
    data = json.loads(path.read_text(encoding="utf-8"))
    data["local"]["contacts.items"] = {"name": "motsecretxyz"}
    path.write_text(json.dumps(data), encoding="utf-8")
    assert contacts.load(Settings.load(path)) == []
    assert "Valeur invalide pour contacts.items" in caplog.text
    assert "motsecretxyz" not in caplog.text


def test_contacts_page(qapp):
    settings, translator = Settings.load(settings_path()), Translator("fr")
    answers = [PAUL, Contact("Paulo", PAUL.number, id=PAUL.id)]
    page = ContactsPage(settings, translator, editor=lambda current: answers.pop(0))
    page.add_card.button.click()
    assert [c.name for c in contacts.load(settings)] == ["Paul"]
    page.cards[0].edit_button.click()
    assert [c.name for c in contacts.load(settings)] == ["Paulo"]
    page.cards[0].delete_button.click()
    assert contacts.load(settings) == [] and page.cards == []


def test_contact_dialog_checks_the_number(qapp):
    dialog = ContactDialog(Translator("fr"), [LEA])
    dialog.name_edit.setText("Paul")
    dialog.number_edit.setText("06 12 34 56 78")
    dialog.save_button.click()
    assert dialog.result_contact is None and "indicatif" in dialog.message.text()
    dialog.number_edit.setText("+33 6 12 34 56 78")
    dialog.save_button.click()
    assert (dialog.result_contact.name, dialog.result_contact.number) == ("Paul", "+33612345678")
