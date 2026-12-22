"""Commandes dites à voix haute (voix de synthèse) → Whisper → Willow entier.

Pas de micro : Piper fabrique la phrase en mémoire. Les vraies voix humaines
sont testées par le propriétaire (micro K66 / HyperX).
"""

import pytest

from tests.test_v1_acceptance import World
from tests.voice_helpers import needs_models, real_models, say, whisper  # noqa: F401
from willow.plugins.base import ResponseKind

pytestmark = needs_models

FR, TOM, EN = "fr_FR-siwis-medium", "fr_FR-tom-medium", "en_US-lessac-medium"


@pytest.fixture
def world():
    return World()


def hear(text, voice):
    return whisper().transcribe(say(text, voice))


@pytest.mark.parametrize("spoken, voice, action", [
    ("Ouvre Spotify.", FR, ("appli", "Spotify")),
    ("Lance Discord.", TOM, ("appli", "Discord")),
    ("Open Spotify.", EN, ("appli", "Spotify")),
    ("Ouvre YouTube.", FR, ("site", "https://www.youtube.com")),
    # Avec la voix Tom, Whisper entend « Prove mon CV » : voix de synthèse en cause.
    ("Trouve mon CV.", FR, ("fichier", "CV 2026.pdf")),
])
def test_open_by_voice(world, spoken, voice, action):
    text = hear(spoken, voice)
    response = world.say(text)
    assert world.done == [action], (text, response.text)


@pytest.mark.parametrize("spoken, voice, call", [
    ("Monte le son.", FR, ("set_volume", 50)),
    ("Baisse le son.", TOM, ("set_volume", 30)),
    ("Volume up.", EN, ("set_volume", 50)),
    ("Musique suivante.", FR, ("press_media_key", "next")),
    ("Mets la luminosité à cinquante.", FR, ("set_brightness", 50)),
])
def test_control_by_voice(world, spoken, voice, call):
    text = hear(spoken, voice)
    world.say(text)
    assert world.system.calls == [call], text


@pytest.mark.parametrize("spoken, voice, intent_word", [
    ("Quelle heure est-il ?", FR, "14"),
    ("What time is it?", EN, "14"),  # Willow répond dans sa langue (ici le français)
    ("Mets un minuteur de cinq minutes.", TOM, None),
    ("Rappelle-moi d'appeler maman dans une heure.", FR, None),
])
def test_questions_by_voice(world, spoken, voice, intent_word):
    text = hear(spoken, voice)
    response = world.say(text)
    assert response.kind in (ResponseKind.ANSWER, ResponseKind.SILENT), (text, response.text)
    if intent_word:
        assert intent_word in response.text, (text, response.text)
    else:
        assert world.timers or world.reminders.store.pending(), (text, response.text)


@pytest.mark.parametrize("spoken, voice", [("Oui.", FR), ("Oui.", TOM), ("Yes.", EN)])
def test_yes_by_voice(world, spoken, voice):
    assert world.say("ouvre spoti").kind is ResponseKind.CONFIRM
    world.say(hear(spoken, voice))
    assert world.done == [("appli", "Spotify")]


@pytest.mark.parametrize("spoken, voice", [("Willow, pause.", EN), ("Willow, mets-toi en pause.", FR)])
def test_willow_pause_by_voice(world, spoken, voice):
    text = hear(spoken, voice)
    assert world.say(text).app_command == "pause", text


def test_whole_chain_with_real_detector(qapp, real_models):
    """Faux micro qui « joue » une phrase de synthèse dans du bruit : vrai détecteur
    de parole, vrai Whisper, jusqu'au signal heard."""
    import numpy as np

    from tests.conftest import process_events_until
    from tests.test_voice_controller import FakeMic, FakeSpeaker
    from willow.voice.controller import VoiceController

    rng = np.random.default_rng(2)
    noise = (rng.standard_normal(16_000) * 0.003).astype(np.float32)
    sound = np.concatenate([noise, say("Quelle heure est-il ?"), noise, noise])
    frames = [sound[i:i + 512] for i in range(0, len(sound) - 511, 512)]
    controller = VoiceController(whisper(), FakeSpeaker(),
                                 mic_factory=lambda name, cb: FakeMic(name, cb, frames))
    heard, failed = [], []
    controller.heard.connect(heard.append)
    controller.failed.connect(failed.append)
    assert controller.listen()
    assert process_events_until(qapp, lambda: heard or failed, timeout_ms=20_000)
    assert failed == [] and "heure" in heard[0].lower()


@pytest.fixture(scope="module")
def replies():
    from willow.voice.dialog import DialogReplies

    return DialogReplies(World().dispatcher.brain, World().dispatcher.intents)


@pytest.mark.parametrize("spoken, voice, expected", [
    ("Oui.", FR, "yes"), ("Oui.", TOM, "yes"), ("Yes.", EN, "yes"),
    ("Non.", FR, "no"), ("Non.", TOM, "no"), ("No.", EN, "no"),
    ("Laisse tomber.", FR, "no"),
])
def test_spoken_yes_no_are_clear(replies, spoken, voice, expected):
    text = hear(spoken, voice)
    assert replies.confirmation(text).value == expected, text


@pytest.mark.parametrize("spoken, voice, index", [
    ("Le deuxième.", FR, 1), ("Le premier.", TOM, 0), ("Numéro trois.", FR, 2),
    ("The second one.", EN, 1),
])
def test_spoken_choices(replies, spoken, voice, index):
    text = hear(spoken, voice)
    assert replies.choice(text, ["Word", "Excel", "PowerPoint"]) == (
        __import__("willow.voice.dialog", fromlist=["Reply"]).Reply.CHOICE, index), text


# --- Micro très faible (K66 réglé à 13 % dans Windows, 22/12/2026) ----------------------


def _listen_to(qapp, sound):
    import numpy as np

    from tests.conftest import process_events_until
    from tests.test_voice_controller import FakeMic, FakeSpeaker
    from willow.voice.controller import VoiceController

    # Précision d'un vrai micro 16 bits, avec un léger souffle.
    rng = np.random.default_rng(3)
    sound = sound + rng.standard_normal(len(sound)) * 3e-5
    sound = (np.round(sound * 32768) / 32768).astype(np.float32)
    frames = [sound[i:i + 512] for i in range(0, len(sound) - 511, 512)]
    controller = VoiceController(whisper(), FakeSpeaker(),
                                 mic_factory=lambda name, cb: FakeMic(name, cb, frames))
    heard, failed = [], []
    controller.heard.connect(heard.append)
    controller.failed.connect(failed.append)
    assert controller.listen()
    assert process_events_until(qapp, lambda: heard or failed, timeout_ms=30_000)
    return heard, failed


@pytest.mark.parametrize("decibels", [-40, -48])
def test_very_quiet_microphone_is_understood(qapp, real_models, decibels):
    import numpy as np

    gain = 10 ** (decibels / 20)
    sound = np.concatenate([np.zeros(8000), say("Monte le son.") * gain, np.zeros(16_000)])
    heard, failed = _listen_to(qapp, sound)
    assert failed == [] and heard == ["Monte le son"]


def test_quiet_noise_is_still_nothing(qapp, real_models):
    import numpy as np

    noise = np.random.default_rng(4).standard_normal(16_000 * 7) * 0.001
    heard, failed = _listen_to(qapp, noise)
    assert heard == [] and failed == ["voice.no_speech"]


@pytest.mark.parametrize("spoken, voice, intent", [
    ("Mets un minuteur de dix minutes.", FR, "info.timer_start"),
    ("Mets un minuteur de dix minutes.", TOM, "info.timer_start"),
    ("Lance un minuteur de cinq minutes.", FR, "info.timer_start"),
    ("Set a timer for five minutes.", EN, "info.timer_start"),
    # « Éteins mon PC » : les deux voix de synthèse avalent « mon » (« Etame PC »).
    ("Éteins mon ordinateur.", FR, "system.shutdown"),
    ("Éteins le PC.", TOM, "system.shutdown"),
    ("Redémarre l'ordinateur.", TOM, "system.restart"),
    ("Monte le son à quatre-vingts.", FR, "system.volume_set"),
    ("Mets de la musique.", FR, "media.play_pause"),
    ("Change de musique.", TOM, "media.next"),
    ("Ferme Spotify.", FR, "close.app"),
    ("Ferme Discord.", TOM, "close.app"),
    ("Close Spotify.", EN, "close.app"),
    ("Ferme la fenêtre.", FR, "close.window"),
])
def test_natural_commands_by_voice(world, spoken, voice, intent):
    text = hear(spoken, voice)
    assert world.dispatcher.brain.parse(text).intent == intent, text
