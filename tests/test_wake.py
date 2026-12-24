"""Mot d'éveil : qui s'adresse à Willow, et qui parle seulement près du micro."""

import numpy as np
import pytest

from tests.voice_helpers import needs_models, real_models, say, whisper  # noqa: F401
from willow.brain.basic import BasicBrain
from willow.plugins import create_plugins
from willow.voice.wake import WakeMatcher

FR, TOM, EN = "fr_FR-siwis-medium", "fr_FR-tom-medium", "en_US-lessac-medium"


@pytest.fixture(scope="module")
def understands():
    brain = BasicBrain([spec for plugin in create_plugins() for spec in plugin.intents])

    def check(text):
        result = brain.parse(text)
        return result.understood and result.intent not in ("assistant.yes", "assistant.no")

    return check


@pytest.fixture
def matcher(understands):
    return WakeMatcher(understands)


@pytest.mark.parametrize("text, command", [
    ("Willow, ouvre Spotify", "Willow, ouvre Spotify"),
    ("willow open spotify", "Willow, open spotify"),
    ("Oui, Willow, monte le son", "Willow, monte le son"),
    ("Ok Willow, quelle heure est-il ?", "Willow, quelle heure est-il ?"),
    ("Willow, Willow, ouvre Discord", "Willow, ouvre Discord"),
    ("Willow, mais un minuteur de 10 minutes", "Willow, Mets un minuteur de 10 minutes"),
    ("Oui, l'eau, ouvre Spotify", "Willow, ouvre Spotify"),  # nom mal entendu
    ("Willow, pause", "Willow, pause"),
])
def test_command_for_willow(matcher, text, command):
    assert matcher.match(text).text == command


@pytest.mark.parametrize("text", ["Willow", "Willow ?", "Hey Willow!", "Willow, Willow"])
def test_name_alone(matcher, text):
    assert matcher.match(text).alone


@pytest.mark.parametrize("text", [
    "", "Oui", "Oui, l'eau", "Ouvre Spotify", "Monte le son", "Oui, l'eau est froide",
    "Willow, est froide", "Willow the money", "Willow come tomorrow", "Willow, c'est un film",
    "J'ai dit à Willow d'ouvrir Spotify", "Willow, oui", "Willow, non", "Pillow", "Will",
])
def test_not_for_willow(matcher, text):
    assert matcher.match(text) is None


def test_any_answer_passes_while_willow_asks(understands):
    matcher = WakeMatcher(understands, answering=lambda: True)
    assert matcher.match("Willow, le deuxième").text == "Willow, le deuxième"
    assert matcher.match("Willow, oui").text == "Willow, oui"
    assert matcher.match("Le deuxième") is None  # sans le nom, jamais
    assert matcher.match("Oui, l'eau est froide") is None


# --- Avec le vrai Whisper et des voix de synthèse --------------------------------------


def heard(text, voice):
    quiet = np.zeros(4800, np.float32)
    return whisper().transcribe_ambient(np.concatenate([quiet, say(text, voice), quiet]))


@needs_models
@pytest.mark.parametrize("text, voice", [
    ("Willow.", FR), ("Willow.", TOM), ("Willow.", EN),
    ("Willow, ouvre Spotify.", FR), ("Willow, ouvre Spotify.", TOM),
    ("Willow, open Spotify.", EN), ("Willow, monte le son.", TOM),
    ("Willow, quelle heure est-il ?", FR), ("Willow, what time is it?", EN),
    ("Willow, mets un minuteur de dix minutes.", FR),
])
def test_spoken_call(matcher, text, voice):
    transcript = heard(text, voice)
    call = matcher.match(transcript)
    assert call is not None and call.alone == (text == "Willow."), transcript


@needs_models
@pytest.mark.parametrize("text, voice", [
    ("Oui, l'eau est froide.", FR), ("Oui, l'eau est froide.", TOM),
    ("Où il a mis ses clés ?", FR), ("Il pleut depuis ce matin.", TOM),
    ("Ouvre la porte.", FR), ("We'll owe them money.", EN),
    ("Will you come tomorrow?", EN), ("The pillow is on the bed.", EN),
])
def test_spoken_near_the_mic(matcher, text, voice):
    transcript = heard(text, voice)
    assert matcher.match(transcript) is None, transcript


# --- Sensibilité --------------------------------------------------------------------------


@pytest.mark.parametrize("text, low, medium, high", [
    ("Willow, ouvre Spotify", True, True, True),
    ("Oui, Willow, monte le son", True, True, True),
    ("Willow", True, True, True),
    ("Oui, l'eau, ouvre Spotify", False, True, True),  # erreur de transcription connue
    ("Wilou, ouvre Spotify", False, False, True),  # nom ressemblant
    ("Hillow, quelle heure est-il ?", False, False, True),
    ("Pillow", False, False, False),
    ("Pillow, il fait beau dehors", False, False, False),
    ("Bonjour, ouvre Spotify", False, False, False),
    ("Oui, ouvre Spotify", False, False, False),
    ("Ouvre Spotify", False, False, False),
])
def test_sensitivity(understands, text, low, medium, high):
    for level, expected in (("low", low), ("medium", medium), ("high", high)):
        matcher = WakeMatcher(understands, sensitivity=lambda: level)
        assert (matcher.match(text) is not None) is expected, level
