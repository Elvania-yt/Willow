"""Reconnaissance des commandes avec les vrais plugins (cahier des charges).

1. Chaque formulation déclarée par un plugin doit donner sa propre intention :
   cela détecte automatiquement les collisions entre plugins.
2. Le tableau PHRASES liste des variantes réalistes (fautes, politesse,
   majuscules) en FR et en EN. On le complète à chaque nouveau plugin.
"""

import re

import pytest

from willow.brain.basic import BasicBrain
from willow.plugins import create_plugins

PLUGINS = create_plugins()
SPECS = [spec for plugin in PLUGINS for spec in plugin.intents]
BRAIN = BasicBrain(SPECS)

SAMPLE_PARAMS = {"target": "Spotify", "query": "recette crêpes", "site": "YouTube", "level": "50"}


def _declared():
    for spec in SPECS:
        for phrase in spec.phrases:
            text = re.sub(r"\{(\w+)\}", lambda m: SAMPLE_PARAMS.get(m.group(1), "truc"), phrase)
            yield pytest.param(text, spec.name, id=f"{spec.name}:{phrase}")


@pytest.mark.parametrize("text, intent", list(_declared()))
def test_every_declared_phrase_gives_its_intent(text, intent):
    assert BRAIN.parse(text).intent == intent


PHRASES = [
    # --- Willow lui-même ---
    ("Willow, qu'est-ce que tu sais faire ?", "assistant.help"),
    ("qu est ce que tu sais faire", "assistant.help"),
    ("What can you do?", "assistant.help"),
    ("Willow, pause", "assistant.pause"),
    ("arrête d'écouter", "assistant.pause"),
    ("stop listening", "assistant.pause"),
    ("Willow, éteins-toi", "assistant.quit"),
    ("eteins toi", "assistant.quit"),
    ("Willow shut down", "assistant.quit"),
    ("quitte", "assistant.quit"),
    ("Willow, ouvre les réglages", "assistant.settings"),
    ("open settings", "assistant.settings"),
    ("Willow ?", "assistant.hello"),
    ("merci !", "assistant.thanks"),
    ("laisse tomber", "assistant.cancel"),
    ("never mind", "assistant.cancel"),
    # --- Applis / « ouvre X » ---
    ("ouvre Spotify", "open.any"),
    ("lance Word", "open.any"),
    ("open Spotify", "open.any"),
    ("launch Word", "open.any"),
    ("ouvr spotify stp", "open.any"),
    ("lance le jeu Minecraft", "apps.open"),
    ("ouvre l'appli Discord", "apps.open"),
    # --- Sites web ---
    ("ouvre YouTube", "open.any"),
    ("va sur YouTube", "web.open"),
    ("cherche recette crêpes", "web.search"),
    ("search crepe recipe", "web.search"),
    ("cherche chats drôles sur YouTube", "web.youtube"),
    ("search funny cats on youtube", "web.youtube"),
    ("go to reddit", "web.open"),
    # --- Musique ---
    ("pause", "media.play_pause"),
    ("suivant", "media.next"),
    ("précédent", "media.previous"),
    ("next", "media.next"),
    ("previous", "media.previous"),
    # --- Contrôle du PC ---
    ("monte le son", "system.volume_up"),
    ("volume up", "system.volume_up"),
    ("luminosité à 50", "system.brightness_set"),
    ("verrouille", "system.lock"),
    ("lock", "system.lock"),
    ("éteins l'ordinateur", "system.shutdown"),
    ("shut down the computer", "system.shutdown"),
    ("redémarre le PC", "system.restart"),
    # Infos rapides
    ("quelle heure est-il ?", "info.time"),
    ("Willow, il est quelle heure", "info.time"),
    ("quel heure il est", "info.time"),
    ("what time is it?", "info.time"),
    ("quel jour sommes-nous ?", "info.date"),
    ("on est quel jour", "info.date"),
    ("what's the date today", "info.date"),
    ("minuteur 10 minutes", "info.timer_start"),
    ("mets un minuteur de 5 min", "info.timer_start"),
    ("lance un minuteur d'une heure et demie", "info.timer_start"),
    ("préviens-moi dans un quart d'heure", "info.timer_start"),
    ("set a timer for 10 minutes", "info.timer_start"),
    ("timer 5 min", "info.timer_start"),
    ("10 minute timer", "info.timer_start"),
    ("mets un minuteur", "info.timer_ask"),
    ("minuteur", "info.timer_ask"),
    ("set a timer", "info.timer_ask"),
    ("timer", "info.timer_ask"),
    ("combien de temps il reste", "info.timer_status"),
    ("time left", "info.timer_status"),
    ("annule le minuteur", "info.timer_cancel"),
    ("arrête le minuteur", "info.timer_cancel"),
    ("stop the timer", "info.timer_cancel"),
    ("cancel the timer", "info.timer_cancel"),
    ("éteins le minuteur", "info.timer_cancel"),
    ("shut down the timer", "info.timer_cancel"),
    # Rappels
    ("rappelle-moi d'appeler Léa à 18h", "reminders.add"),
    ("Willow, rappelle moi de sortir le chien demain", "reminders.add"),
    ("fais-moi penser à acheter du pain ce soir", "reminders.add"),
    ("rappel demain 9h dentiste", "reminders.add"),
    ("remind me to call mom at 6pm", "reminders.add"),
    ("rappelle-moi", "reminders.ask"),
    ("mes rappels", "reminders.list"),
    ("quels sont mes rappels ?", "reminders.list"),
    ("show my reminders", "reminders.list"),
    ("annule le rappel", "reminders.cancel"),
    ("annule le rappel du dentiste", "reminders.cancel"),
    ("cancel the reminder", "reminders.cancel"),
    ("arrête le rappel", "reminders.cancel"),
    ("stop the reminder", "reminders.cancel"),
    ("annule tous mes rappels", "reminders.cancel_all"),
    ("delete all reminders", "reminders.cancel_all"),
    # Fichiers
    ("trouve mon CV", "files.find"),
    ("Willow, trouve-moi la facture de mars", "files.find"),
    ("cherche mon rapport de stage", "files.find"),
    ("cherche mes photos de vacances", "files.find"),
    ("où est mon budget", "files.find"),
    ("find my resume", "files.find"),
    ("locate budget 2026", "files.find"),
    ("ouvre le fichier budget", "files.open"),
    ("open the file report.docx", "files.open"),
    ("ouvre la facture de mars", "open.any"),
]


@pytest.mark.parametrize("text, intent", PHRASES)
def test_phrase_table(text, intent):
    assert BRAIN.parse(text).intent == intent


# Ce qui ne doit JAMAIS éteindre Willow.
NOT_WILLOW_QUIT = [
    "éteins l'ordinateur",
    "éteins le pc",
    "shut down the computer",
    "turn off the computer",
    "éteins l'écran",
    "coupe le son",
]


@pytest.mark.parametrize("text", NOT_WILLOW_QUIT)
def test_shutdown_with_object_never_quits_willow(text):
    assert BRAIN.parse(text).intent != "assistant.quit"
