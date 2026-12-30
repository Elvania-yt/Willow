"""Recette de la 3.1 : chaque commande de la V1, dite après « Willow », sans raccourci.

Chaîne complète sans micro : Piper « dit » la phrase en mémoire, l'écoute permanente
l'entend (vrai détecteur de parole, vrai Whisper), reconnaît son nom, puis Willow
entier (faux lanceurs) exécute la commande. Et une conversation ordinaire ne
déclenche rien.
"""

from types import SimpleNamespace

import numpy as np
import pytest

from tests.conftest import process_events_until
from tests.test_v15_acceptance import EN, FR, TOM, VoiceWorld
from tests.test_voice_controller import FakeMic
from tests.voice_helpers import needs_models, real_models, say, whisper  # noqa: F401
from willow.app import WillowApp
from willow.plugins.base import ResponseKind
from willow.voice.controller import new_silero
from willow.voice.wake import WakeMatcher
from willow.voice.wake_listener import WakeListener

pytestmark = needs_models

PAUSE = np.zeros(16_000, np.float32)


class WakeWorld(VoiceWorld):
    """Willow toujours à l'écoute, à la sensibilité par défaut."""

    def __init__(self, qapp):
        super().__init__()
        self.qapp = qapp
        self.calls = []
        self.sentences = 0
        # La vraie règle de l'application : est-ce une commande ou un raccourci perso ?
        app = SimpleNamespace(dispatcher=self.dispatcher)
        FakeMic.instances.clear()
        self.listener = WakeListener(
            self, WakeMatcher(lambda text: WillowApp._is_wake_command(app, text)),
            lambda: "", lambda name, on_frame: FakeMic(name, on_frame), new_silero)
        self.listener.called.connect(lambda text, boosted: self.calls.append(text))
        self.listener._heard = self._count_when_handled(self.listener._heard)
        self.listener.start()
        assert process_events_until(
            qapp, lambda: FakeMic.instances and FakeMic.instances[0].started)

    def transcribe_ambient(self, sound):
        return whisper().transcribe_ambient(sound)

    def _count_when_handled(self, heard):
        """Une phrase compte une fois l'appel décidé et envoyé, pas dès sa transcription :
        sur un PC chargé, le test regarderait trop tôt."""
        def wrapper(*args):
            try:
                return heard(*args)
            finally:
                self.sentences += 1
        return wrapper

    def near_the_mic(self, *spoken):
        """Dit des phrases près du micro ; rend les appels entendus."""
        before = self.sentences
        for text, voice in spoken:
            sound = np.concatenate([PAUSE, say(text, voice), PAUSE])
            for i in range(0, len(sound) - 511, 512):
                FakeMic.instances[0].on_frame(sound[i:i + 512])
        assert process_events_until(self.qapp, lambda: self.sentences - before >= len(spoken),
                                    timeout_ms=60_000)
        process_events_until(self.qapp, lambda: False, timeout_ms=100)
        return self.calls

    def call(self, text, voice):
        calls = self.near_the_mic((text, voice))
        assert len(calls) == 1 and calls[0], f"{text} : {calls}"
        return calls[0], self.say(calls[0])


@pytest.fixture
def world(qapp, real_models):
    world = WakeWorld(qapp)
    yield world
    world.listener.stop()


@pytest.mark.parametrize("spoken, voice, action", [
    ("Willow, ouvre Spotify.", FR, ("appli", "Spotify")),
    ("Willow, lance Word.", TOM, ("appli", "Word")),
    ("Willow, open Spotify.", EN, ("appli", "Spotify")),
    ("Willow, ouvre YouTube.", TOM, ("site", "https://www.youtube.com")),
    ("Willow, open YouTube.", EN, ("site", "https://www.youtube.com")),
    ("Willow, trouve mon CV.", FR, ("fichier", "CV 2026.pdf")),
    ("Willow, find my resume.", EN, ("fichier", "CV 2026.pdf")),
    ("Willow, ouvre la facture de mars.", FR, ("fichier", "Facture mars 2026.pdf")),
])
def test_open_things(world, spoken, voice, action):
    heard, response = world.call(spoken, voice)
    assert world.done == [action], (heard, response.text)


@pytest.mark.parametrize("spoken, voice, call", [
    ("Willow, monte le son.", TOM, ("set_volume", 50)),
    ("Willow, volume up.", EN, ("set_volume", 50)),
    ("Willow, baisse le son.", FR, ("set_volume", 30)),
    ("Willow, luminosité à cinquante.", FR, ("set_brightness", 50)),
    ("Willow, musique suivante.", FR, ("press_media_key", "next")),
    ("Willow, next song.", EN, ("press_media_key", "next")),
])
def test_pc_and_music(world, spoken, voice, call):
    heard, response = world.call(spoken, voice)
    assert world.system.calls == [call], (heard, response.text)


@pytest.mark.parametrize("spoken, voice, yes, call", [
    ("Willow, verrouille le PC.", FR, ("Oui.", TOM), "lock_workstation"),
    # Pas « éteins l'ordinateur » avec Tom : Whisper entend « Willow est un ordinateur »,
    # et Willow a raison d'ignorer une phrase pareille.
    ("Willow, éteins le PC.", TOM, ("Oui.", FR), "shutdown_computer"),
    ("Willow, shut down the computer.", EN, ("Yes.", EN), "shutdown_computer"),
])
def test_power_actions_still_ask_first(world, spoken, voice, yes, call):
    heard, question = world.call(spoken, voice)
    assert question.kind is ResponseKind.CONFIRM and world.system.calls == [], heard
    world.answer(*yes, question)
    assert world.system.calls == [(call,)]


@pytest.mark.parametrize("spoken, voice", [("Willow, quelle heure est-il ?", TOM),
                                           ("Willow, what time is it?", EN)])
def test_time(world, spoken, voice):
    heard, response = world.call(spoken, voice)
    assert response.text == "Il est 14 heures 30.", heard


@pytest.mark.parametrize("spoken, voice", [("Willow, mets un minuteur de dix minutes.", FR),
                                           ("Willow, set a timer for ten minutes.", EN)])
def test_timer(world, spoken, voice):
    heard, _ = world.call(spoken, voice)
    assert world.timers == [600], heard


@pytest.mark.parametrize("spoken, voice, app_command", [
    ("Willow, pause.", FR, "pause"),
    ("Willow, éteins-toi.", TOM, "quit"),
    ("Willow, shut down.", EN, "quit"),
])
def test_willow_commands(world, spoken, voice, app_command):
    heard, response = world.call(spoken, voice)
    assert response.app_command == app_command, (heard, response.text)


@pytest.mark.parametrize("voice", [FR, TOM, EN])
def test_name_alone(world, voice):
    assert world.near_the_mic(("Willow.", voice)) == [""]


def test_conversation_changes_nothing(world):
    for sentence in (
        ("Oui, l'eau est froide.", FR), ("Ouvre la porte, il pleut.", TOM),
        ("Tu peux monter le son ?", FR), ("Quelle heure est-il ?", TOM),
        ("Éteins la lumière, s'il te plaît.", FR), ("Will you come tomorrow?", EN),
        ("I will open the door.", EN), ("The pillow is on the bed.", EN)):
        world.near_the_mic(sentence)  # une à la fois, comme en vrai
    assert world.calls == [] and world.done == [] and world.system.calls == []
