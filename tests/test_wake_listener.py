"""Écoute permanente, avec un faux micro : elle seule, puis dans l'application entière."""

import numpy as np
import pytest

from tests.conftest import process_events_until
from tests.test_app_voice import app, reply, voice  # noqa: F401
from tests.test_voice_controller import (
    QUIET, SENTENCE, SPEECH, FakeMic, FakeTranscriber, fake_vad,
)
from tests.voice_helpers import needs_models, real_models, say, whisper  # noqa: F401
from willow.voice import wake_listener
from willow.voice.controller import VoiceState
from willow.voice.wake import WakeMatcher
from willow.voice.wake_listener import WakeListener


def settle(qapp, ms=200):
    process_events_until(qapp, lambda: False, timeout_ms=ms)


def play(frames=SENTENCE, mic=None):
    mic = mic or FakeMic.instances[-1]
    for frame in frames:
        mic.on_frame(frame)


@pytest.fixture
def make(qapp, monkeypatch):
    FakeMic.instances.clear()
    built = []

    def build(text="Willow, ouvre Spotify", fail=False):
        transcriber = FakeTranscriber(text)
        transcriber.transcribe_ambient = transcriber.transcribe
        listener = WakeListener(transcriber, WakeMatcher(lambda t: "Spotify" in t),
                                lambda: "Casque", lambda n, cb: FakeMic(n, cb, None, fail),
                                lambda: fake_vad)
        calls = []
        listener.called.connect(lambda text, boosted: calls.append(text))
        built.append(listener)
        return listener, transcriber, calls

    yield build
    for listener in built:
        listener.stop()


def started(qapp, count=1):
    return process_events_until(
        qapp, lambda: len(FakeMic.instances) >= count and FakeMic.instances[-1].started)


def test_command_is_heard_and_the_mic_stays_open(make, qapp):
    listener, _, calls = make()
    listener.start()
    assert started(qapp)
    play()
    assert process_events_until(qapp, lambda: len(calls) == 1)
    play()  # et la suivante, sans rien relancer
    assert process_events_until(qapp, lambda: len(calls) == 2)
    assert calls[0] == "Willow, ouvre Spotify"
    assert len(FakeMic.instances) == 1 and not FakeMic.instances[0].stopped
    listener.stop()
    assert FakeMic.instances[0].stopped


def test_other_sentences_leave_no_trace(make, qapp, caplog):
    caplog.set_level("DEBUG")
    listener, transcriber, calls = make("On mange quoi ce soir")
    listener.start()
    assert started(qapp)
    play()
    assert process_events_until(qapp, lambda: transcriber.sounds)
    settle(qapp)
    assert calls == [] and "mange" not in caplog.text


def test_long_talk_is_not_transcribed(make, qapp):
    listener, transcriber, calls = make()
    listener.start()
    assert started(qapp)
    play([SPEECH] * 380)  # plus de 12 s sans pause : télé, conversation
    settle(qapp)
    assert transcriber.sounds == [] and calls == []


def test_name_alone_hands_over_the_open_mic(make, qapp):
    listener, _, calls = make("Willow")
    listener.start()
    assert started(qapp)
    play()
    assert process_events_until(qapp, lambda: calls)
    play([SPEECH] * 3)  # la commande a déjà commencé
    source = listener.take()
    assert source.mic is FakeMic.instances[0] and not source.mic.stopped
    assert source.frames.qsize() >= 3
    assert not listener.running and listener.take() is None


def test_stop_closes_a_mic_nobody_took(make, qapp):
    listener, _, calls = make("Willow")
    listener.start()
    assert started(qapp)
    play()
    assert process_events_until(qapp, lambda: calls)
    listener.stop()
    assert FakeMic.instances[0].stopped and listener.take() is None


def test_old_call_never_takes_the_mic_of_a_new_listen(make, qapp):
    listener, _, calls = make("Willow")
    listener.start()
    assert started(qapp)
    play()
    assert process_events_until(qapp, lambda: calls)
    listener.stop()
    listener.start()
    assert started(qapp, 2)
    assert listener.take() is None and listener.running
    assert not FakeMic.instances[1].stopped


def test_stop_during_transcription_drops_the_call(make, qapp):
    listener, transcriber, calls = make()
    transcriber.release.clear()
    listener.start()
    assert started(qapp)
    play()
    settle(qapp, 100)
    listener.stop()
    transcriber.release.set()
    settle(qapp)
    assert calls == []


def test_missing_mic_is_retried(make, qapp, monkeypatch):
    monkeypatch.setattr(wake_listener, "RETRY_SECONDS", 0.02)
    listener, _, _ = make(fail=True)
    listener.start()
    assert process_events_until(qapp, lambda: len(FakeMic.instances) >= 3)
    assert listener.running


def test_unplugged_mic_is_reopened(make, qapp, monkeypatch):
    monkeypatch.setattr(wake_listener, "RETRY_SECONDS", 0.02)
    monkeypatch.setattr(wake_listener, "SILENT_MIC_SECONDS", 0.2)
    listener, _, _ = make()
    listener.start()
    assert started(qapp, 2)
    assert FakeMic.instances[0].stopped


# --- Dans l'application -------------------------------------------------------------------


@pytest.fixture
def awake(app, qapp, voice, monkeypatch):
    """Willow en écoute permanente, micro ouvert et silencieux."""
    # Hors écran, Qt donne toujours le clavier à la barre ; en vrai elle s'ouvre sans.
    monkeypatch.setattr(type(app.bar), "isActiveWindow", lambda self: False)
    voice.frames = None
    voice.transcriber.transcribe_ambient = voice.transcriber.transcribe
    app.settings.set("general.first_run_done", True)
    app.settings.set("voice.wake", True)
    assert started(qapp)
    return app


def say_near(voice, text, frames=SENTENCE):
    voice.transcriber.text = text
    play(frames)


def test_off_by_default_and_never_synced(app, qapp):
    from willow.core.settings import SCHEMA

    settle(qapp, 100)
    assert FakeMic.instances == [] and not app.wake.running
    setting = next(s for s in SCHEMA if s.key == "voice.wake")
    assert setting.default is False and setting.synced is False


def test_command_in_one_go_is_answered_out_loud(awake, qapp, voice):
    say_near(voice, "Willow, quelle heure est-il ?")
    assert process_events_until(qapp, lambda: voice.speaker.said, timeout_ms=5000)
    assert voice.speaker.said[0][0].startswith("Il est") and awake.bar.isVisible()
    # Le micro se rouvre une fois la réponse dite.
    assert process_events_until(qapp, lambda: awake.wake.running)


def test_other_sentences_do_nothing(awake, qapp, voice):
    for text in ("Quelle heure est-il ?", "Willow, il fait beau dehors", "Willow, oui"):
        count = len(voice.transcriber.sounds)
        say_near(voice, text)
        assert process_events_until(qapp, lambda: len(voice.transcriber.sounds) > count)
        settle(qapp, 100)
    assert not awake.bar.isVisible() and voice.speaker.said == []


def test_name_alone_then_the_command(awake, qapp, voice):
    say_near(voice, "Willow")
    assert process_events_until(qapp, lambda: awake.voice.is_listening)
    assert awake.bar.isVisible() and awake.bar.is_listening
    assert len(FakeMic.instances) == 1  # le même micro, jamais refermé
    say_near(voice, "quelle heure est-il")
    assert process_events_until(qapp, lambda: voice.speaker.said, timeout_ms=5000)
    assert FakeMic.instances[0].stopped


def test_command_started_before_the_mic_changes_hands(awake, qapp, voice):
    say_near(voice, "Willow", SENTENCE + [SPEECH] * 30)  # enchaîne presque aussitôt
    assert process_events_until(qapp, lambda: awake.voice.is_listening)
    voice.transcriber.text = "quelle heure est-il"
    play([QUIET] * 30, FakeMic.instances[0])
    assert process_events_until(qapp, lambda: voice.speaker.said, timeout_ms=5000)


def test_name_alone_then_nothing_closes_quietly(awake, qapp, voice):
    say_near(voice, "Willow")
    assert process_events_until(qapp, lambda: awake.voice.is_listening)
    play([QUIET] * 200)
    assert process_events_until(qapp, lambda: not awake.bar.isVisible())
    assert voice.speaker.said == []
    assert process_events_until(qapp, lambda: awake.wake.running)


def test_mic_is_closed_while_willow_speaks(awake, qapp, voice):
    voice.speaker.block = True
    awake.voice.speak("Une longue réponse")
    assert not awake.wake.running
    # Un micro en train de s'ouvrir se referme aussitôt ouvert.
    assert process_events_until(qapp, lambda: all(m.stopped for m in FakeMic.instances))
    awake.voice.stop_speaking()
    assert awake.wake.running


def test_mic_is_closed_in_pause_and_in_text_mode(awake, qapp, voice):
    awake.state.pause()
    assert not awake.wake.running and FakeMic.instances[-1].stopped
    awake.state.resume()
    assert awake.wake.running
    awake.settings.set("voice.mode", "text")
    assert not awake.wake.running
    awake.settings.set("voice.mode", "hotkey")
    awake.settings.set("voice.wake", False)
    assert not awake.wake.running


def test_mic_never_reopens_while_willow_quits(awake, qapp, voice):
    voice.speaker.block = True
    awake.voice.speak("Une longue réponse")
    assert process_events_until(qapp, lambda: voice.speaker.said)
    awake.shutdown()
    awake.voice.state_changed.emit(VoiceState.IDLE)  # fin de phrase reçue trop tard
    awake.voice._state = VoiceState.IDLE
    awake._on_voice_state(VoiceState.IDLE)
    settle(qapp, 100)
    assert not awake.wake.running and all(m.stopped for m in FakeMic.instances)


def test_willow_pause_by_name(awake, qapp, voice):
    say_near(voice, "Willow, pause")
    assert process_events_until(qapp, lambda: awake.state.is_paused)
    assert not awake.wake.running


def test_hotkey_takes_over(awake, qapp, voice):
    awake._on_hotkey()
    assert awake.voice.is_listening and not awake.wake.running
    assert FakeMic.instances[0].stopped
    awake._on_hotkey()  # ferme la barre
    assert awake.wake.running


def test_dangerous_action_still_needs_a_clear_yes(awake, qapp, voice):
    say_near(voice, "Willow, éteins l'ordinateur")
    assert process_events_until(qapp, lambda: awake._question is not None, timeout_ms=5000)
    reply(awake, qapp, voice, "Oui, l'eau")
    assert process_events_until(
        qapp, lambda: any("Oui ou non" in t for t, _ in voice.speaker.said))
    reply(awake, qapp, voice, "Non")
    assert process_events_until(qapp, lambda: not awake.dispatcher.has_pending)


def test_yes_from_a_boosted_call_never_confirms(awake, qapp, voice, monkeypatch):
    from willow.plugins.base import confirm, silent
    from willow.voice import audio

    done = []
    awake.settings.set("voice.speak", False)
    awake.voice.available = lambda: False  # pas d'écoute automatique de la réponse
    response = confirm("Éteindre ?", lambda: done.append(1) or silent())
    awake.dispatcher._remember(response)
    awake.bar.open()
    awake.show_response(response)
    del awake.voice.available
    awake._sync_wake()
    awake._on_wake("Willow, oui", True)
    settle(qapp)
    assert done == [] and awake.dispatcher.has_pending


def test_bar_opened_by_name_never_takes_the_keyboard_and_closes_alone(awake, qapp, voice,
                                                                       monkeypatch):
    focus = []
    monkeypatch.setattr(awake.bar, "take_focus", lambda: focus.append(1))
    awake.settings.set("voice.speak", False)
    say_near(voice, "Willow, quelle heure est-il ?")
    assert process_events_until(qapp, lambda: awake.bar.response.isVisible(), timeout_ms=5000)
    assert focus == [] and awake.wake_bar_timer.isActive()
    for _ in range(11):
        awake._on_wake_bar_tick()
    assert awake.bar.isVisible()
    awake._on_wake_bar_tick()
    assert not awake.bar.isVisible() and not awake.wake_bar_timer.isActive()


def test_personal_shortcut_by_name(awake, qapp, voice):
    from tests.test_shortcuts import routine
    from willow.core import shortcuts

    shortcuts.save(awake.settings, [routine("Heure", ("mode soirée",), ("quelle heure est-il",))])
    say_near(voice, "Willow, mode soirée")
    assert process_events_until(qapp, lambda: voice.speaker.said, timeout_ms=5000)
    assert voice.speaker.said[0][0].startswith("Il est")


# --- Vrai détecteur de parole et vrai Whisper (voix de synthèse, en mémoire) --------------


@needs_models
def test_real_ears(qapp, real_models):
    """Une conversation, puis un appel : seul l'appel est entendu."""
    from willow.brain.basic import BasicBrain
    from willow.plugins import create_plugins
    from willow.voice.controller import new_silero

    brain = BasicBrain([spec for plugin in create_plugins() for spec in plugin.intents])
    FakeMic.instances.clear()
    listener = WakeListener(whisper(), WakeMatcher(lambda t: brain.parse(t).understood),
                            lambda: "", lambda n, cb: FakeMic(n, cb), new_silero)
    calls = []
    listener.called.connect(lambda text, boosted: calls.append(text))
    listener.start()
    try:
        assert started(qapp)
        pause = np.zeros(16_000, np.float32)
        sound = np.concatenate([
            pause, say("Oui, l'eau est froide."), pause,
            say("Ouvre la porte, il pleut.", "fr_FR-tom-medium"), pause,
            say("Willow, ouvre Spotify."), pause])
        play([sound[i:i + 512] for i in range(0, len(sound) - 511, 512)])
        assert process_events_until(qapp, lambda: calls, timeout_ms=120_000)
        assert calls == ["Willow, ouvre Spotify"]
    finally:
        listener.stop()
