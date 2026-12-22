"""Plugin « Willow lui-même » : pause, extinction, réglages, aide, politesse.

Règle du cahier des charges : une commande d'extinction sans objet explicite
(« ordinateur », « PC », « computer »…) vise Willow. Les mots interdits
ci-dessous garantissent qu'« éteins l'ordinateur » n'éteint jamais Willow
(et inversement, c'est le plugin Contrôle du PC qui s'en charge).
"""

from __future__ import annotations

from willow.plugins.base import (
    IntentSpec,
    Plugin,
    PluginContext,
    Response,
    answer,
    silent,
)

# Objets qui désignent autre chose que Willow.
NOT_WILLOW = frozenset(
    {
        "ordinateur", "ordi", "pc", "computer", "machine", "laptop", "windows",
        "systeme", "system", "session", "ecran", "screen", "volume", "son", "sound",
        "musique", "music", "chanson", "song", "video", "wifi", "bluetooth", "lumiere",
        "light", "lights", "lumieres", "minuteur", "timer", "alarme", "alarm", "rappel", "reminder",
        "fenetre", "window", "appli", "application", "app", "tout", "everything", "all",
    }
)


class AssistantPlugin(Plugin):
    id = "assistant"
    help_key = "help.assistant"
    intents = (
        IntentSpec(
            "assistant.help",
            ("qu'est-ce que tu sais faire", "que sais-tu faire", "tu sais faire quoi",
             "qu'est-ce que tu peux faire", "que peux-tu faire", "aide", "aide-moi",
             "comment ça marche", "quelles sont tes capacités", "willow aide"),
            ("what can you do", "help", "help me", "what do you do", "how does it work",
             "show me what you can do", "willow help"),
        ),
        IntentSpec(
            "assistant.pause",
            ("willow pause", "willow mets-toi en pause", "mets-toi en pause",
             "arrête d'écouter", "arrête de m'écouter", "willow arrête d'écouter", "coupe le micro",
             "coupe ton micro"),
            ("willow pause", "pause yourself", "stop listening", "willow stop listening",
             "go to sleep"),
            forbidden_words=NOT_WILLOW,
        ),
        IntentSpec(
            "assistant.resume",
            ("willow reprends", "reprends l'écoute", "réveille-toi", "willow réveille-toi",
             "écoute-moi", "willow écoute-moi"),
            ("willow resume", "resume listening", "wake up", "willow wake up",
             "start listening"),
            forbidden_words=NOT_WILLOW,
        ),
        IntentSpec(
            "assistant.quit",
            ("willow éteins-toi", "éteins-toi", "éteins", "ferme-toi", "willow ferme-toi", "quitte",
             "willow quitte", "arrête-toi", "willow arrête-toi", "éteins willow",
             "ferme willow", "quitte willow"),
            ("willow shut down", "shut down", "shutdown", "turn off", "turn yourself off",
             "quit", "exit", "willow quit", "close willow", "quit willow"),
            forbidden_words=NOT_WILLOW,
        ),
        IntentSpec(
            "assistant.settings",
            ("ouvre les réglages", "ouvre tes réglages", "réglages", "réglages de willow",
             "ouvre les réglages de willow", "paramètres de willow", "tes paramètres",
             "ouvre tes paramètres", "willow ouvre les réglages", "ouvre le panneau de willow"),
            ("open settings", "open your settings", "settings", "willow settings",
             "open willow settings", "preferences"),
        ),
        # Dialogue : traité par le répartiteur (porte sur la question en cours).
        IntentSpec(
            "assistant.yes",
            ("oui", "ouais", "ouep", "oui vas-y", "vas-y", "confirme", "je confirme",
             "d'accord", "c'est ça", "exactement", "bien sûr", "oui merci", "carrément", "ok"),
            ("yes", "yeah", "yep", "yup", "sure", "confirm", "go ahead", "do it", "okay",
             "correct", "of course", "yes please", "ok"),
        ),
        IntentSpec(
            "assistant.no",
            ("non", "nan", "non merci", "pas du tout", "surtout pas", "pas maintenant"),
            ("no", "nope", "no thanks", "don't", "do not", "not now"),
        ),
        IntentSpec(
            "assistant.cancel",
            ("laisse tomber", "willow laisse tomber", "annule", "annuler", "oublie",
             "oublie ça", "tant pis", "rien", "laisse"),
            ("never mind", "nevermind", "willow never mind", "cancel", "forget it",
             "forget about it", "nothing"),
        ),
        IntentSpec(
            "assistant.hello",
            ("willow", "salut", "bonjour", "coucou", "salut willow", "bonjour willow",
             "t'es là", "tu es là"),
            ("hello", "hi", "hello willow", "hi willow", "are you there"),
        ),
        IntentSpec(
            "assistant.thanks",
            ("merci", "merci willow", "merci beaucoup", "c'est gentil"),
            ("thanks", "thank you", "thanks willow", "thank you willow"),
        ),
    )

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        if intent == "assistant.help":
            lines = [ctx.tr(p.help_key) for p in ctx.plugins if p.help_key]
            return answer("\n".join([ctx.tr("help.intro"), *(f"• {line}" for line in lines)]))
        if intent == "assistant.pause":
            return silent(app_command="pause")
        if intent == "assistant.resume":
            return silent(app_command="resume")
        if intent == "assistant.quit":
            return silent(app_command="quit")
        if intent == "assistant.settings":
            return silent(app_command="settings")
        if intent == "assistant.hello":
            return answer(ctx.tr("assistant.hello"))
        if intent == "assistant.thanks":
            return answer(ctx.tr("assistant.thanks"))
        if intent in ("assistant.yes", "assistant.no", "assistant.cancel"):
            return silent()  # normalement intercepté par le répartiteur
        raise ValueError(f"Intention inconnue : {intent}")
