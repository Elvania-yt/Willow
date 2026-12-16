"""Plugin Musique : « pause », « suivant », « précédent ».

Utilise les touches multimédia de Windows : ça marche avec Spotify, YouTube,
le lecteur Windows… sans savoir lequel joue. Windows n'a qu'une touche
lecture/pause : « pause » et « reprends » appuient sur la même.

« Willow, pause » vise Willow (plugin assistant), « pause » seul vise la musique.
"""

from __future__ import annotations

import logging

from willow.plugins.base import IntentSpec, Plugin, PluginContext, Response, error, silent
from willow.services import system_control

log = logging.getLogger("willow.media")


class MediaPlugin(Plugin):
    id = "media"
    help_key = "help.media"
    intents = (
        IntentSpec(
            "media.play_pause",
            ("pause", "mets pause", "mets en pause", "pause la musique", "mets la musique en pause",
             "lecture", "reprends la musique", "relance la musique", "remets la musique",
             "joue la musique", "play"),
            ("pause", "pause the music", "pause music", "play", "resume the music",
             "resume music", "play music", "play the music"),
        ),
        IntentSpec(
            "media.next",
            ("suivant", "suivante", "chanson suivante", "musique suivante", "morceau suivant",
             "piste suivante", "passe à la suivante", "passe la chanson", "next"),
            ("next", "next song", "next track", "skip", "skip this song", "skip the song"),
        ),
        IntentSpec(
            "media.previous",
            ("précédent", "précédente", "chanson précédente", "musique précédente",
             "morceau précédent", "piste précédente", "remets la précédente"),
            ("previous", "previous song", "previous track", "last song", "go back a song"),
        ),
        IntentSpec(
            "media.stop",
            ("stop", "arrête la musique", "coupe la musique", "stoppe la musique"),
            ("stop", "stop the music", "stop music", "stop playing"),
        ),
    )

    KEYS = {
        "media.play_pause": "play_pause",
        "media.next": "next",
        "media.previous": "previous",
        "media.stop": "stop",
    }

    def __init__(self, backend=system_control):
        self._backend = backend

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        key = self.KEYS[intent]
        try:
            self._backend.press_media_key(key)
        except OSError:
            log.exception("Touche multimédia %s refusée", key)
            return error(ctx.tr("media.failed"))
        return silent()
