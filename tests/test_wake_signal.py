"""Signal de réveil : animation, son, « Oui ? », au choix et cumulables."""

import pytest
from PySide6.QtCore import QAbstractAnimation

from tests.conftest import process_events_until
from tests.test_app_voice import app, voice  # noqa: F401
from tests.test_voice_controller import SENTENCE, SPEECH, FakeMic
from tests.test_wake_listener import awake, say_near  # noqa: F401
from willow.voice.earcons import Earcon, Earcons


class Sounds:
    def __init__(self):
        self.played = []

    def play(self, earcon, always=False):
        self.played.append((earcon, always))
        return True


@pytest.fixture
def sounds(awake):
    awake.voice._earcons = Sounds()
    return awake.voice._earcons


def pulsing(app):
    return app.bar.pulse_animation.state() == QAbstractAnimation.State.Running


def call(app, qapp, voice, text="Willow", frames=SENTENCE):
    say_near(voice, text, frames)
    assert process_events_until(qapp, lambda: app.bar.isVisible())


def test_animation_only_by_default(awake, qapp, voice, sounds):
    call(awake, qapp, voice)
    assert pulsing(awake) and awake.voice.is_listening
    assert sounds.played == [] and voice.speaker.said == []


def test_glow_is_drawn_then_gone(awake, qapp, voice):
    call(awake, qapp, voice)
    awake.bar.pulse_animation.setCurrentTime(300)
    assert awake.bar._glow == 1.0
    assert not awake.bar.grab().isNull()  # dessin sans erreur
    awake.bar.hide()
    assert awake.bar._glow == 0.0 and not pulsing(awake)


def test_animation_can_be_turned_off(awake, qapp, voice):
    awake.settings.set("voice.wake_animation", False)
    call(awake, qapp, voice)
    assert not pulsing(awake) and awake.voice.is_listening


def test_sound(awake, qapp, voice, sounds):
    awake.settings.set("voice.wake_sound", True)
    call(awake, qapp, voice)
    # Une seule fois, même si les sons d'écoute sont coupés.
    assert sounds.played == [(Earcon.LISTEN, True)]


def test_sound_does_not_depend_on_listening_sounds(monkeypatch):
    played = []
    monkeypatch.setattr(Earcons, "_play", staticmethod(played.append))
    assert Earcons(lambda: False).play(Earcon.LISTEN, always=True)


def test_yes_then_the_command(awake, qapp, voice):
    awake.settings.set("voice.wake_reply", True)
    voice.speaker.block = True
    call(awake, qapp, voice)
    assert process_events_until(qapp, lambda: voice.speaker.said)
    assert voice.speaker.said == [("Oui ?", "fr")]
    # Micro fermé pendant que Willow parle, rouvert juste après.
    assert all(m.stopped for m in FakeMic.instances) and not awake.wake.running
    voice.speaker.block = False
    voice.speaker._current.set()
    assert process_events_until(qapp, lambda: awake.voice.is_listening)
    say_near(voice, "quelle heure est-il")
    assert process_events_until(qapp, lambda: len(voice.speaker.said) == 2, timeout_ms=5000)
    assert voice.speaker.said[1][0].startswith("Il est")


def test_no_yes_when_the_command_already_started(awake, qapp, voice):
    awake.settings.set("voice.wake_reply", True)
    call(awake, qapp, voice, frames=SENTENCE + [SPEECH] * 30)
    assert awake.voice.is_listening and voice.speaker.said == []


def test_no_yes_for_a_command_in_one_go(awake, qapp, voice):
    awake.settings.set("voice.wake_reply", True)
    call(awake, qapp, voice, "Willow, quelle heure est-il ?")
    assert process_events_until(qapp, lambda: voice.speaker.said, timeout_ms=5000)
    assert voice.speaker.said[0][0].startswith("Il est")


def test_sensitivity_setting_is_used_at_once(awake, qapp, voice):
    awake.settings.set("voice.wake_sensitivity", "high")
    call(awake, qapp, voice, "Wilou, quelle heure est-il ?")
    assert process_events_until(qapp, lambda: voice.speaker.said, timeout_ms=5000)
