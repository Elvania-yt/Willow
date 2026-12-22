import numpy as np
import pytest

from tests.voice_helpers import needs_models, real_models, say, whisper  # noqa: F401
from willow.voice.stt import clean_transcript


@pytest.mark.parametrize("raw, clean", [
    ("Ouvre Spotify.", "Ouvre Spotify"),
    ("  Quelle heure est-il ?  ", "Quelle heure est-il ?"),
    ("- Où il a pause ?", "Willow, pause ?"),
    ("Ouilot, éteins-toi !", "Willow, éteins-toi !"),
    ("Ou élo ? quelle heure est-il ?", "Willow, quelle heure est-il ?"),
    ("Ouelo ouvre les réglages.", "Willow, ouvre les réglages"),
    ("Willow, pause.", "Willow, pause"),
    # De vraies phrases qui ressemblent : jamais touchées.
    ("Oui, le premier.", "Oui, le premier"),
    ("Où est le fichier ?", "Où est le fichier ?"),
    ("Oui", "Oui"),
])
def test_clean_transcript(raw, clean):
    assert clean_transcript(raw) == clean


@pytest.mark.parametrize("noise", [
    "", "   ", "...", "♪♪", "-",
    "Sous-titres réalisés par la communauté d'Amara.org",
    "Merci d'avoir regardé cette vidéo !",
    "Thanks for watching!",
])
def test_whisper_inventions_are_dropped(noise):
    assert clean_transcript(noise) == ""


@needs_models
def test_too_short_sound_is_ignored():
    assert whisper().transcribe(np.zeros(1000, dtype=np.float32)) == ""


@needs_models
@pytest.mark.parametrize("amplitude", [0.0, 0.001])
def test_silence_gives_nothing(amplitude):
    rng = np.random.default_rng(1)
    sound = (rng.standard_normal(32_000) * amplitude).astype(np.float32)
    assert whisper().transcribe(sound) == ""


@pytest.mark.parametrize("raw, clean", [
    ("Mais un minuteur de 5 minutes.", "Mets un minuteur de 5 minutes"),
    ("Met la musique en pause.", "Mets la musique en pause"),
    ("Willow, mais la luminosité à 50", "Willow, Mets la luminosité à 50"),
    ("Mer minuteur de une minute.", "Mets minuteur de une minute"),  # micro faible, 22/12
    ("Mer un minuteur de 5 minutes.", "Mets un minuteur de 5 minutes"),
    ("Mer calme", "Mer calme"),  # ni article ni mot de commande : jamais touché
    ("Mais non", "Mais non"),  # vraie réponse : jamais touchée
    ("Oui, l'eau. Quelle heure est-il ?", "Willow, Quelle heure est-il ?"),
])
def test_common_french_mishearings(raw, clean):
    assert clean_transcript(raw) == clean


@needs_models
def test_guided_recognition_is_used(real_models, caplog):
    text = whisper().transcribe(say("Oui.", "fr_FR-tom-medium"))
    assert "Reconnaissance guidée indisponible" not in caplog.text
    assert text.lower().startswith("oui")
