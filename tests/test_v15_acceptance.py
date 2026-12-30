"""Recette de la V1.5 : chaque commande de la V1, dite à voix haute, en français et en anglais.

Chaîne complète sans micro : Piper « dit » la phrase en mémoire (deux voix
françaises, une anglaise), le détecteur de parole et Whisper l'écoutent, puis
Willow entier (faux lanceurs) l'exécute. Les réponses aux questions passent par
la règle stricte des dialogues à la voix.

Critère de fin de la V1.5 (version 1.5.0) : tout passe par le raccourci. Le mot
d'éveil « Willow » est reporté (voir docs/decisions/v1.5-voix.md).
"""

import pytest

from tests.test_v1_acceptance import World
from tests.voice_helpers import needs_models, real_models, say, whisper  # noqa: F401
from willow.plugins.base import ResponseKind
from willow.voice.dialog import DialogReplies, Reply
from willow.voice.vad import Phase, SileroVad, UtteranceDetector
from tests.voice_helpers import REAL_MODELS

pytestmark = needs_models

FR, TOM, EN = "fr_FR-siwis-medium", "fr_FR-tom-medium", "en_US-lessac-medium"


class VoiceWorld(World):
    def __init__(self):
        super().__init__()
        self.replies = DialogReplies(self.dispatcher.brain, self.dispatcher.intents)
        self.vad = SileroVad(str(REAL_MODELS / "silero-vad" / "silero_vad.onnx"))

    def hear(self, text, voice):
        """Phrase dite → détecteur de parole → Whisper (comme au micro)."""
        import numpy as np

        sound = np.concatenate([np.zeros(8000, np.float32), say(text, voice),
                                np.zeros(16000, np.float32)])
        detector = UtteranceDetector(self.vad)
        for i in range(0, len(sound) - 511, 512):
            if detector.feed(sound[i:i + 512]) is Phase.DONE:
                break
        assert detector.phase is Phase.DONE, text
        return whisper().transcribe(detector.audio())

    def speak(self, text, voice):
        heard = self.hear(text, voice)
        return heard, self.say(heard)

    def answer(self, text, voice, question):
        """Réponse dite à une question, avec la règle stricte."""
        heard = self.hear(text, voice)
        if question.kind is ResponseKind.CONFIRM:
            reply = self.replies.confirmation(heard)
            assert reply in (Reply.YES, Reply.NO), heard
            return heard, self.dispatcher.answer_confirmation(reply is Reply.YES)
        reply, index = self.replies.choice(heard, [c.label for c in question.choices])
        assert reply is Reply.CHOICE, heard
        return heard, self.dispatcher.answer_choice(index)


@pytest.fixture
def world():
    return VoiceWorld()


# --- Applis, sites, fichiers --------------------------------------------------------


@pytest.mark.parametrize("spoken, voice, action", [
    ("Ouvre Spotify.", FR, ("appli", "Spotify")),
    ("Lance Word.", TOM, ("appli", "Word")),
    ("Open Spotify.", EN, ("appli", "Spotify")),
    ("Launch Word.", EN, ("appli", "Word")),
    ("Ouvre YouTube.", TOM, ("site", "https://www.youtube.com")),
    ("Open YouTube.", EN, ("site", "https://www.youtube.com")),
    ("Trouve mon CV.", FR, ("fichier", "CV 2026.pdf")),
    ("Find my resume.", EN, ("fichier", "CV 2026.pdf")),
    ("Ouvre la facture de mars.", FR, ("fichier", "Facture mars 2026.pdf")),
])
def test_open_things(world, spoken, voice, action):
    heard, response = world.speak(spoken, voice)
    assert world.done == [action], (heard, response.text)


@pytest.mark.parametrize("spoken, voice", [("Cherche recette crêpes.", FR),
                                           ("Search crepe recipe.", EN)])
def test_web_search(world, spoken, voice):
    heard, _ = world.speak(spoken, voice)
    assert world.done and world.done[0][0] == "site" and "google" in world.done[0][1], heard


def test_several_files_then_pick_by_voice(world):
    heard, question = world.speak("Trouve mes factures.", FR)
    assert question.kind is ResponseKind.CHOICES, heard
    world.answer("La deuxième.", TOM, question)
    assert len(world.done) == 1 and world.done[0][0] == "fichier"


# --- Contrôle du PC et musique ----------------------------------------------------------


@pytest.mark.parametrize("spoken, voice, call", [
    ("Monte le son.", TOM, ("set_volume", 50)),
    ("Volume up.", EN, ("set_volume", 50)),
    ("Baisse le son.", FR, ("set_volume", 30)),
    ("Luminosité à cinquante.", FR, ("set_brightness", 50)),
    ("Pause.", FR, ("press_media_key", "play_pause")),
    ("Suivant.", TOM, ("press_media_key", "next")),
    ("Précédent.", FR, ("press_media_key", "previous")),
    ("Next.", EN, ("press_media_key", "next")),
    ("Previous.", EN, ("press_media_key", "previous")),
])
def test_pc_and_music(world, spoken, voice, call):
    heard, response = world.speak(spoken, voice)
    assert world.system.calls == [call], (heard, response.text)


@pytest.mark.parametrize("spoken, voice, no, yes, call", [
    ("Verrouille le PC.", FR, "Non.", ("Oui.", TOM), "lock_workstation"),
    ("Lock the computer.", EN, "No.", ("Yes.", EN), "lock_workstation"),
    ("Éteins l'ordinateur.", TOM, "Non.", ("Oui.", FR), "shutdown_computer"),
    ("Shut down the computer.", EN, "No.", ("Yes.", EN), "shutdown_computer"),
])
def test_power_actions_ask_first_and_need_a_clear_yes(world, spoken, voice, no, yes, call):
    heard, question = world.speak(spoken, voice)
    assert question.kind is ResponseKind.CONFIRM and world.system.calls == [], heard
    world.answer(no, voice, question)
    assert world.system.calls == []
    _, question = world.speak(spoken, voice)
    world.answer(*yes, question)
    assert world.system.calls == [(call,)]


# --- Infos rapides ---------------------------------------------------------------------


@pytest.mark.parametrize("spoken, voice", [("Quelle heure est-il ?", TOM), ("What time is it?", EN)])
def test_time(world, spoken, voice):
    heard, response = world.speak(spoken, voice)
    assert response.text == "Il est 14 heures 30.", heard


@pytest.mark.parametrize("spoken, voice", [("Minuteur dix minutes.", FR),
                                           ("Set a timer for ten minutes.", EN)])
def test_timer(world, spoken, voice):
    heard, _ = world.speak(spoken, voice)
    assert world.timers == [600], heard


@pytest.mark.parametrize("spoken, voice, task", [
    ("Rappelle-moi d'appeler Léa à dix-huit heures.", FR, "appeler"),
    ("Remind me to call Lea at six pm.", EN, "call"),
])
def test_reminder(world, spoken, voice, task):
    heard, response = world.speak(spoken, voice)
    tasks = [r.task for r in world.reminders.store.pending()]
    assert len(tasks) == 1 and task in tasks[0].lower(), (heard, response.text)


# --- Willow lui-même ---------------------------------------------------------------------


@pytest.mark.parametrize("spoken, voice, app_command", [
    ("Willow, pause.", FR, "pause"),
    ("Willow, pause.", EN, "pause"),
    ("Willow, éteins-toi.", TOM, "quit"),
    ("Willow, shut down.", EN, "quit"),
])
def test_willow_commands(world, spoken, voice, app_command):
    heard, response = world.speak(spoken, voice)
    assert response.app_command == app_command, (heard, response.text)


@pytest.mark.parametrize("spoken, voice", [("Qu'est-ce que tu sais faire ?", FR),
                                           ("What can you do?", EN)])
def test_help(world, spoken, voice):
    heard, response = world.speak(spoken, voice)
    assert "spotify" in response.text.lower(), (heard, response.text)


@pytest.mark.parametrize("spoken, voice", [("Laisse tomber.", TOM), ("Never mind.", EN)])
def test_never_mind(world, spoken, voice):
    heard, response = world.speak(spoken, voice)
    assert response.kind is ResponseKind.SILENT, (heard, response.text)
