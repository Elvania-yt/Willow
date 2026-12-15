"""« Ouvre X » : trouve ce que X désigne, dans l'ordre appli → site → fichier.

Chaque plugin capable d'ouvrir quelque chose répond via resolve_open(). On
prend le premier plugin (dans l'ordre de PLUGIN_CLASSES) qui a une réponse
sûre. Si plusieurs réponses sûres se valent, on demande laquelle. Si rien
n'est sûr, on propose la meilleure piste (« Tu voulais dire Spotify ? »),
sinon une recherche web.

« ouvre le site X » / « ouvre l'appli X » / « ouvre le fichier X » forcent le
choix : ces formulations sont déclarées par les plugins concernés.
"""

from __future__ import annotations

from willow.plugins.base import (
    Choice,
    IntentSpec,
    OpenMatch,
    Plugin,
    PluginContext,
    Response,
    choices,
    confirm,
    error,
)

SURE_SCORE = 85.0
MAYBE_SCORE = 60.0
# Écart sous lequel deux réponses sûres se valent. Un mot de plus dans le nom
# coûte 2 points : « Windows PowerShell » l'emporte donc sur « … (x86) ».
TIE_MARGIN = 2.0
MAX_CHOICES = 6


def pick(matches: list[OpenMatch], target: str, ctx: PluginContext) -> Response | None:
    """Ouvre la réponse sûre, ou demande laquelle. None si rien de sûr."""
    sure = sorted((m for m in matches if m.score >= SURE_SCORE), key=lambda m: -m.score)
    if not sure:
        return None
    top = sure[0]
    tied = [m for m in sure if top.score - m.score < TIE_MARGIN]
    labels = []
    unique = []
    for match in tied:
        if match.label not in labels:
            labels.append(match.label)
            unique.append(match)
    if len(unique) > 1:
        return choices(
            ctx.tr("open.which", target=target),
            [Choice(m.label, m.action) for m in unique[:MAX_CHOICES]],
        )
    return top.action()


def best_guess(matches: list[OpenMatch]) -> OpenMatch | None:
    maybes = [m for m in matches if MAYBE_SCORE <= m.score < SURE_SCORE]
    return max(maybes, key=lambda m: m.score, default=None)


def not_found(target: str, ctx: PluginContext, guess: OpenMatch | None) -> Response:
    """Rien de sûr : suggestion, sinon proposition de recherche web."""
    if guess is not None:
        return confirm(ctx.tr("open.did_you_mean", target=target, label=guess.label), guess.action)
    web = ctx.plugin("web")
    if web is not None and hasattr(web, "search"):
        return confirm(ctx.tr("open.not_found_search", target=target),
                       lambda: web.search(target, ctx))
    return error(ctx.tr("open.not_found", target=target))


class OpenPlugin(Plugin):
    id = "open"
    intents = (
        IntentSpec(
            "open.any",
            ("ouvre {target}", "ouvrir {target}", "lance {target}", "lancer {target}",
             "démarre {target}", "démarrer {target}", "affiche {target}"),
            ("open {target}", "launch {target}", "start {target}", "run {target}",
             "bring up {target}"),
        ),
    )

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        target = params["target"]
        everything: list[OpenMatch] = []
        for plugin in ctx.plugins:
            if plugin is self:
                continue
            matches = plugin.resolve_open(target, ctx)
            response = pick(matches, target, ctx)
            if response is not None:
                return response
            everything.extend(matches)
        return not_found(target, ctx, best_guess(everything))
