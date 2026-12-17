import pytest

from willow.core.dispatcher import Dispatcher
from willow.core.history import History
from willow.core.i18n import Translator
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.plugins import create_plugins
from willow.plugins.base import PluginContext
from willow.voice.dialog import DialogReplies, Reply


@pytest.fixture(scope="module")
def replies():
    settings = Settings.load(settings_path())
    ctx = PluginContext(settings, Translator("fr"), history=History(settings))
    dispatcher = Dispatcher(create_plugins(), ctx)
    return DialogReplies(dispatcher.brain, dispatcher.intents)


@pytest.mark.parametrize("text", ["oui", "Oui.", "OUI !", "oui oui", "Willow, oui", "ouais",
                                  "oui merci", "d'accord", "vas-y", "yes", "Yes, please",
                                  "go ahead", "ok"])
def test_clear_yes(replies, text):
    assert replies.confirmation(text) is Reply.YES


@pytest.mark.parametrize("text", ["non", "Non.", "non merci", "no", "nope", "annule",
                                  "laisse tomber", "never mind", "pas maintenant"])
def test_clear_no(replies, text):
    assert replies.confirmation(text) is Reply.NO


@pytest.mark.parametrize("text", [
    # Erreurs de transcription vues avec Whisper : jamais prises pour un oui.
    "Oui, l'eau", "Oi!", "RUII", "Rui", "Où il", "oui mais non", "ouais peut-être",
    "euh", "hmm", "je sais pas", "oui non", "",
])
def test_doubtful_answers_are_unclear(replies, text):
    assert replies.confirmation(text) is Reply.UNCLEAR


def test_other_command_replaces_the_question(replies):
    assert replies.confirmation("quelle heure est-il") is Reply.OTHER
    assert replies.confirmation("ouvre Spotify") is Reply.OTHER


@pytest.mark.parametrize("text, index", [("le deuxième", 1), ("2", 1), ("deux", 1),
                                         ("the first one", 0), ("le dernier", 2),
                                         ("Excel", 1)])
def test_choices(replies, text, index):
    assert replies.choice(text, ["Word", "Excel", "PowerPoint"]) == (Reply.CHOICE, index)


def test_choice_answers_that_are_not_a_choice(replies):
    labels = ["Word", "Excel"]
    assert replies.choice("oui", labels) == (Reply.UNCLEAR, None)
    assert replies.choice("annule", labels) == (Reply.NO, None)
    assert replies.choice("quelle heure est-il", labels) == (Reply.OTHER, None)
    assert replies.choice("le septième", labels)[0] is Reply.UNCLEAR
