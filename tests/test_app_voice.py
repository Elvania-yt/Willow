"""L'application entière, pilotée à la voix (faux micro, fausse transcription, faux haut-parleur)."""

import uuid

import pytest

from tests.conftest import process_events_until
from tests.test_voice_controller import SENTENCE, FakeMic, FakeSpeaker, FakeTranscriber, fake_vad
from willow.app import WillowApp
from willow.core.paths import settings_path
from willow.core.settings import Settings
from willow.plugins.base import ResponseKind
from willow.voice.controller import VoiceController


class Voice:
    """Ce que « dit » l'utilisateur au prochain appui sur le raccourci."""

    def __init__(self):
        self.transcriber = FakeTranscriber()
        self.speaker = FakeSpeaker()
        self.frames = SENTENCE
        self.ready = True

    def controller(self, settings, translator):
        return VoiceController(
            self.transcriber, self.speaker,
            microphone_name=lambda: settings.get("voice.microphone"),
            language=lambda: translator.language,
            mic_factory=lambda name, cb: FakeMic(name, cb, self.frames),
            vad_factory=lambda: fake_vad, ready=lambda: self.ready)


@pytest.fixture
def voice():
    FakeMic.instances.clear()
    return Voice()


@pytest.fixture
def app(qapp, voice):
    settings = Settings.load(settings_path())
    settings.set("general.hotkey", "ctrl+alt+shift+f21")
    settings.set("general.language", "fr")
    willow = WillowApp([])
    willow.qt_app = qapp
    willow.settings = settings
    willow.voice_factory = voice.controller
    willow.setup(f"WillowTest-{uuid.uuid4().hex[:8]}")
    yield willow
    willow.shutdown()


def speak_to(app, qapp, voice, text):
    """Appui sur le raccourci, phrase dite, attend la réponse de Willow."""
    voice.transcriber.text = text
    responses = []
    app.runner.finished.connect(responses.append)
    app._on_hotkey()
    assert process_events_until(qapp, lambda: responses, timeout_ms=5000)
    app.runner.finished.disconnect(responses.append)
    qapp.processEvents()
    return responses[0]


def test_hotkey_opens_bar_and_listens(app, qapp, voice):
    voice.frames = None  # personne ne parle encore
    app._on_hotkey()
    assert app.bar.isVisible() and app.bar.is_listening and app.voice.is_listening
    assert app.bar.edit.placeholderText() == "Je t'écoute…"
    assert app.bar.level.isVisible()
    assert FakeMic.instances[0].started


def test_spoken_question_is_answered_out_loud(app, qapp, voice):
    response = speak_to(app, qapp, voice, "quelle heure est-il")
    assert app.bar.edit.text() == "quelle heure est-il"  # ce que Willow a compris
    assert process_events_until(qapp, lambda: voice.speaker.said)
    text, language = voice.speaker.said[0]
    assert text == response.text and language == "fr"
    assert "quelle heure est-il" in app.bar._history


def test_typed_command_is_not_spoken(app, qapp, voice):
    responses = []
    app.runner.finished.connect(responses.append)
    app.bar.open()
    app.bar.edit.setText("quelle heure est-il")
    app.bar._submit()
    assert process_events_until(qapp, lambda: responses, timeout_ms=5000)
    qapp.processEvents()
    assert voice.speaker.said == []


def test_silent_success_is_not_spoken(app, qapp, voice):
    speak_to(app, qapp, voice, "Willow, pause")
    assert app.state.is_paused and not app.bar.isVisible()
    assert voice.speaker.said == []


def test_spoken_answers_can_be_turned_off(app, qapp, voice):
    app.settings.set("voice.speak", False)
    speak_to(app, qapp, voice, "quelle heure est-il")
    process_events_until(qapp, lambda: False, timeout_ms=200)
    assert voice.speaker.said == []


def test_typing_stops_listening(app, qapp, voice):
    voice.frames = None
    app._on_hotkey()
    app.bar.edit.textEdited.emit("o")
    assert not app.voice.is_listening and not app.bar.is_listening
    assert FakeMic.instances[0].stopped
    assert app.bar.edit.placeholderText() != "Je t'écoute…"


def test_closing_the_bar_closes_the_mic(app, qapp, voice):
    voice.frames = None
    app._on_hotkey()
    app._on_hotkey()  # deuxième appui pendant l'écoute : la barre se ferme
    assert not app.bar.isVisible()
    assert FakeMic.instances[0].stopped and not app.voice.is_listening


def test_hotkey_while_bar_shows_a_question_listens_again(app, qapp, voice):
    speak_to(app, qapp, voice, "quelle heure est-il")
    voice.frames = None
    app._on_hotkey()
    assert app.bar.isVisible() and app.voice.is_listening
    assert app.bar.response.isVisible()  # la réponse précédente reste lisible


def test_pause_keeps_the_mic_closed_until_the_hotkey(app, qapp, voice):
    app.state.pause()
    assert not FakeMic.instances
    voice.frames = None
    app._on_hotkey()  # le raccourci réveille Willow et l'écoute
    assert not app.state.is_paused and app.voice.is_listening


def test_pausing_silences_willow(app, qapp, voice):
    voice.speaker.block = True
    app.voice.speak("Une longue réponse")
    assert process_events_until(qapp, lambda: voice.speaker.said)
    app.state.pause()
    assert voice.speaker.stopped >= 1


def test_text_mode_never_opens_the_mic(app, qapp, voice):
    app.settings.set("voice.mode", "text")
    app._on_hotkey()
    assert app.bar.isVisible() and not app.bar.is_listening and not FakeMic.instances
    app._on_hotkey()
    assert not app.bar.isVisible()


def test_without_models_the_hotkey_is_the_text_bar(app, qapp, voice):
    voice.ready = False
    app._on_hotkey()
    assert app.bar.isVisible() and not app.bar.is_listening and not FakeMic.instances


def test_nothing_heard_shows_a_message(app, qapp, voice):
    from tests.test_voice_controller import QUIET

    voice.frames = [QUIET] * 200
    app._on_hotkey()
    assert process_events_until(qapp, lambda: app.bar.response.isVisible())
    assert app.bar.response.text() == "Je n'ai rien entendu."
    assert not app.bar.is_listening


def test_choices_are_read_out_loud(app, qapp, voice):
    from willow.plugins.base import Choice, choices

    app._spoken_turn = True
    app.show_response(choices("Lequel ?", [Choice("Word", lambda: None),
                                           Choice("WordPad", lambda: None)]))
    assert process_events_until(qapp, lambda: voice.speaker.said)
    assert voice.speaker.said[0][0] == "Lequel ? 1, Word ; 2, WordPad."


# --- Étape 6 : dialogues à la voix ---------------------------------------------------


def reply(app, qapp, voice, text):
    """L'utilisateur répond dans le micro ouvert par Willow (écoute automatique)."""
    assert process_events_until(qapp, lambda: app.voice.is_listening), "Willow n'écoute pas"
    voice.transcriber.text = text
    mic = FakeMic.instances[-1]
    for frame in SENTENCE:
        mic.on_frame(frame)


def ask(app, qapp, voice, response, spoken=True):
    """Willow pose une question (comme le répartiteur), à l'oral ou à l'écrit."""
    app.dispatcher._remember(response)
    app.bar.open()
    app._spoken_turn = spoken
    app.show_response(response)


def wait_done(qapp, calls, timeout_ms=5000):
    return process_events_until(qapp, lambda: calls, timeout_ms=timeout_ms)


@pytest.fixture
def silent_mic(voice):
    voice.frames = None  # le micro reste ouvert, muet, jusqu'à reply()
    return voice


def test_spoken_question_listens_for_the_answer(app, qapp, silent_mic):
    from willow.plugins.base import confirm, silent

    ask(app, qapp, silent_mic, confirm("Tu confirmes ?", lambda: silent()))
    assert process_events_until(qapp, lambda: app.voice.is_listening)
    assert silent_mic.speaker.said[0][0] == "Tu confirmes ?"
    assert app.bar.buttons.isVisible() and app.bar.is_listening


def test_clear_yes_confirms(app, qapp, silent_mic):
    from willow.plugins.base import confirm, silent

    done = []
    ask(app, qapp, silent_mic, confirm("Tu confirmes ?", lambda: done.append(1) or silent()))
    reply(app, qapp, silent_mic, "Oui.")
    assert wait_done(qapp, done)


def test_yes_that_had_to_be_boosted_never_confirms(app, qapp, silent_mic, monkeypatch):
    """Micro trop faible : un « oui » amplifié a pu être inventé dans le souffle."""
    from willow.plugins.base import confirm, silent
    from willow.voice import audio

    done = []
    monkeypatch.setattr(audio, "boost_quiet", lambda sound: sound * 1.0)  # copie = amplifié
    ask(app, qapp, silent_mic, confirm("Éteindre ?", lambda: done.append(1) or silent()))
    reply(app, qapp, silent_mic, "Oui.")
    assert process_events_until(
        qapp, lambda: any("trop faiblement" in t for t, _ in silent_mic.speaker.said))
    assert app.dispatcher.has_pending and done == []
    monkeypatch.setattr(audio, "boost_quiet", lambda sound: sound)  # voix assez forte
    reply(app, qapp, silent_mic, "oui")
    assert wait_done(qapp, done)


def test_no_cancels(app, qapp, silent_mic):
    from willow.plugins.base import confirm, silent

    done = []
    ask(app, qapp, silent_mic, confirm("Tu confirmes ?", lambda: done.append(1) or silent()))
    reply(app, qapp, silent_mic, "Non merci")
    assert process_events_until(qapp, lambda: not app.dispatcher.has_pending)
    process_events_until(qapp, lambda: False, timeout_ms=200)
    assert done == []


@pytest.mark.parametrize("heard", ["Oui, l'eau", "Oi!", "Ouais peut-être", "euh"])
def test_unclear_answer_asks_again_and_does_nothing(app, qapp, silent_mic, heard):
    from willow.plugins.base import confirm, silent

    done = []
    ask(app, qapp, silent_mic, confirm("Tu confirmes ?", lambda: done.append(1) or silent()))
    reply(app, qapp, silent_mic, heard)
    assert process_events_until(
        qapp, lambda: any("Oui ou non" in t for t, _ in silent_mic.speaker.said))
    assert app.dispatcher.has_pending and done == []
    assert "Tu confirmes ?" in app.bar.response.text() and app.bar.buttons.isVisible()
    # Willow réécoute : un « oui » net passe alors.
    reply(app, qapp, silent_mic, "oui")
    assert wait_done(qapp, done)


def test_gives_up_after_two_unclear_retries(app, qapp, silent_mic):
    from willow.plugins.base import confirm, silent

    done = []
    ask(app, qapp, silent_mic, confirm("Tu confirmes ?", lambda: done.append(1) or silent()))
    for _ in range(3):
        reply(app, qapp, silent_mic, "hmm")
        process_events_until(qapp, lambda: not app.voice.is_listening)
    assert process_events_until(qapp, lambda: not app.dispatcher.has_pending)
    assert app.bar.response.text() == "Je laisse tomber : rien n'a été fait."
    assert silent_mic.speaker.said[-1][0] == "Je laisse tomber : rien n'a été fait."
    assert done == [] and not app.bar.buttons.isVisible()


def test_another_command_replaces_the_question(app, qapp, silent_mic):
    from willow.plugins.base import ResponseKind, confirm, silent

    done, responses = [], []
    app.runner.finished.connect(responses.append)
    ask(app, qapp, silent_mic, confirm("Tu confirmes ?", lambda: done.append(1) or silent()))
    reply(app, qapp, silent_mic, "quelle heure est-il")
    assert process_events_until(qapp, lambda: responses)
    assert responses[0].kind is ResponseKind.ANSWER and done == []
    assert not app.dispatcher.has_pending


@pytest.mark.parametrize("heard, expected", [("Le deuxième.", "B"), ("deux", "B"),
                                             ("WordPad", "B"), ("le dernier", "C")])
def test_choice_by_voice(app, qapp, silent_mic, heard, expected):
    from willow.plugins.base import Choice, choices, silent

    picked = []
    options = [Choice(n, lambda n=n: picked.append(n) or silent()) for n in ("A", "B", "C")]
    options[1].label = "WordPad"
    ask(app, qapp, silent_mic, choices("Lequel ?", options))
    reply(app, qapp, silent_mic, heard)
    assert wait_done(qapp, picked)
    assert picked == [expected]


def test_unclear_choice_asks_for_a_number(app, qapp, silent_mic):
    from willow.plugins.base import Choice, choices, silent

    picked = []
    options = [Choice(n, lambda n=n: picked.append(n) or silent()) for n in ("Word", "Excel")]
    ask(app, qapp, silent_mic, choices("Lequel ?", options))
    reply(app, qapp, silent_mic, "oui")  # oui… mais lequel ?
    assert process_events_until(
        qapp, lambda: any("de 1 à 2" in t for t, _ in silent_mic.speaker.said))
    assert picked == [] and app.bar.buttons.isVisible()
    reply(app, qapp, silent_mic, "le premier")
    assert wait_done(qapp, picked) and picked == ["Word"]


def test_cancel_a_choice_by_voice(app, qapp, silent_mic):
    from willow.plugins.base import Choice, choices, silent

    picked = []
    ask(app, qapp, silent_mic, choices("Lequel ?", [Choice("Word", lambda: picked.append(1) or silent())]))
    reply(app, qapp, silent_mic, "laisse tomber")
    assert process_events_until(qapp, lambda: not app.dispatcher.has_pending)
    assert picked == []


def test_typed_question_answered_by_voice_is_strict_too(app, qapp, silent_mic):
    from willow.plugins.base import confirm, silent

    done = []
    ask(app, qapp, silent_mic, confirm("Tu confirmes ?", lambda: done.append(1) or silent()),
        spoken=False)
    process_events_until(qapp, lambda: False, timeout_ms=100)
    assert not app.voice.is_listening and silent_mic.speaker.said == []  # écrit : rien de dit
    app._on_hotkey()  # on répond quand même à la voix
    reply(app, qapp, silent_mic, "Oui, l'eau")
    assert process_events_until(qapp, lambda: app.voice.is_listening)  # redemande
    assert done == [] and app.dispatcher.has_pending


def test_silence_keeps_the_question(app, qapp, voice):
    from tests.test_voice_controller import QUIET
    from willow.plugins.base import confirm, silent

    voice.frames = [QUIET] * 200
    ask(app, qapp, voice, confirm("Tu confirmes ?", lambda: silent()))
    assert process_events_until(qapp, lambda: "Je n'ai rien entendu" in app.bar.response.text())
    assert "Tu confirmes ?" in app.bar.response.text() and app.bar.buttons.isVisible()
    assert app.dispatcher.has_pending


def test_without_spoken_answers_listens_right_away(app, qapp, silent_mic):
    from willow.plugins.base import confirm, silent

    app.settings.set("voice.speak", False)
    ask(app, qapp, silent_mic, confirm("Tu confirmes ?", lambda: silent()))
    assert process_events_until(qapp, lambda: app.voice.is_listening)
    assert silent_mic.speaker.said == []


def test_typing_stops_the_dialog(app, qapp, silent_mic):
    from willow.plugins.base import confirm, silent

    ask(app, qapp, silent_mic, confirm("Tu confirmes ?", lambda: silent()))
    assert process_events_until(qapp, lambda: app.voice.is_listening)
    app.bar.edit.textEdited.emit("o")
    assert not app.voice.is_listening


def test_closing_the_bar_ends_the_dialog(app, qapp, silent_mic):
    from willow.plugins.base import confirm, silent

    silent_mic.speaker.block = True
    ask(app, qapp, silent_mic, confirm("Tu confirmes ?", lambda: silent()))
    app.bar.hide()
    process_events_until(qapp, lambda: False, timeout_ms=200)
    assert not app.voice.is_listening and app._question is None


# --- V2 : raccourcis perso, à l'écrit et à la voix ------------------------------------


def test_shortcut_from_settings_works_by_voice_and_text(app, qapp, voice):
    from tests.test_shortcuts import routine
    from willow.core import shortcuts

    shortcuts.save(app.settings, [routine("Heure", ("donne-moi l'heure",), ("quelle heure est-il",))])
    response = speak_to(app, qapp, voice, "Donne-moi l'heure.")
    assert response.text.startswith("Il est")
    assert process_events_until(qapp, lambda: voice.speaker.said)
    voice.speaker.said.clear()
    responses = []
    app.runner.finished.connect(responses.append)
    app.bar.open()
    app.bar.edit.setText("donne moi l'heure")
    app.bar._submit()
    assert process_events_until(qapp, lambda: responses)
    assert responses[0].text.startswith("Il est") and voice.speaker.said == []


def test_alias_created_by_voice_then_used(app, qapp, voice):
    """V2 étape 5 : « quand je dis X, fais Y » à la voix, oui à la voix, puis X marche."""
    from willow.core import shortcuts

    response = speak_to(app, qapp, voice, "Quand je dis donne l'heure stp, quelle heure est-il.")
    assert "quand tu dis « donne l'heure stp »" in response.text
    voice.frames = None  # Willow écoute la réponse
    responses = []
    app.runner.finished.connect(responses.append)
    reply(app, qapp, voice, "Oui.")
    # Sous forte charge, la question elle-même peut arriver ici en retard : on attend
    # la réponse au « oui ».
    answered = lambda: [r for r in responses if r.kind is not ResponseKind.CONFIRM]
    assert process_events_until(qapp, answered, timeout_ms=5000)
    app.runner.finished.disconnect(responses.append)
    assert answered()[0].text.startswith("C'est noté")
    assert shortcuts.load(app.settings)[0].phrases == ("donne l'heure stp",)
    voice.frames = SENTENCE
    voice.speaker.said.clear()
    response = speak_to(app, qapp, voice, "Donne l'heure, stp.")
    assert response.text.startswith("Il est")
