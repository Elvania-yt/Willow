"""L'application entière, pilotée à la voix (faux micro, fausse transcription, faux haut-parleur)."""

import uuid

import pytest

from tests.conftest import process_events_until
from tests.test_voice_controller import SENTENCE, FakeMic, FakeSpeaker, FakeTranscriber, fake_vad
from willow.app import WillowApp
from willow.core.paths import settings_path
from willow.core.settings import Settings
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


def test_spoken_confirmation_can_be_answered_by_voice(app, qapp, voice):
    response = speak_to(app, qapp, voice, "efface tous les rappels")
    from willow.plugins.base import ResponseKind

    assert response.kind is ResponseKind.CONFIRM
    assert app.bar.buttons.isVisible()
    response = speak_to(app, qapp, voice, "non")
    assert response.kind is not ResponseKind.CONFIRM
    assert not app.dispatcher.has_pending


def test_choices_are_read_out_loud(app, qapp, voice):
    from willow.plugins.base import Choice, choices

    app._spoken_turn = True
    app.show_response(choices("Lequel ?", [Choice("Word", lambda: None),
                                           Choice("WordPad", lambda: None)]))
    assert process_events_until(qapp, lambda: voice.speaker.said)
    assert voice.speaker.said[0][0] == "Lequel ? 1, Word ; 2, WordPad."
