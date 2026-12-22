"""« Ouvre X » : trouve ce que X désigne parmi les applis, les sites et les fichiers.

Chaque plugin capable d'ouvrir quelque chose répond via resolve_open(). La
réponse la plus sûre gagne ; à égalité, l'ordre de PLUGIN_CLASSES décide
(appli, puis site, puis fichier). Ainsi « ouvre discord » ouvre l'appli si
elle est installée, mais « ouvre google » ouvre le site plutôt que Google
Chrome (le site correspond exactement, l'appli seulement en partie).

Si plusieurs réponses sûres se valent, on demande laquelle. Si rien n'est
sûr, on propose la meilleure piste (« Tu voulais dire Spotify ? »), sinon une
recherche web.

« ouvre le site X » / « ouvre l'appli X » forcent le choix : ces
formulations sont déclarées par les plugins concernés.
"""

from __future__ import annotations

from typing import Callable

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
# Écart sous lequel deux réponses sûres se valent. Un mot de plus dans un nom
# d'appli coûte 2 points : « Windows PowerShell » l'emporte sur « … (x86) ».
TIE_MARGIN = 2.0
MAX_CHOICES = 6
PERFECT_SCORE = 100.0


def remembered(match: OpenMatch, target: str, ctx: PluginContext) -> Callable[[], Response]:
    """Action qui retient ce choix pour « ouvre {target} » (apprentissage)."""

    def action() -> Response:
        ctx.learn("choice", target, match.learn_key)
        return match.action()

    return action


def learned_match(matches: list[OpenMatch], target: str, ctx: PluginContext) -> OpenMatch | None:
    """Le choix fait la dernière fois pour cette demande, s'il est encore plausible."""
    label = ctx.learned("choice", target)
    if not label:
        return None
    return next((m for m in matches if m.learn_key == label and m.score >= MAYBE_SCORE), None)


def pick(matches: list[OpenMatch], target: str, ctx: PluginContext) -> Response | None:
    """Ouvre la réponse sûre, ou demande laquelle. None si rien de sûr."""
    learned = learned_match(matches, target, ctx)
    if learned is not None:
        return learned.action()
    sure = sorted((m for m in matches if m.score >= SURE_SCORE), key=lambda m: -m.score)
    if not sure:
        return None
    top = sure[0]
    unique: list[OpenMatch] = []
    for match in sure:
        if top.score - match.score < TIE_MARGIN and match.label not in [u.label for u in unique]:
            unique.append(match)
    if len(unique) > 1:
        return choices(
            ctx.tr("open.which", target=target),
            [Choice(m.label, remembered(m, target, ctx)) for m in unique[:MAX_CHOICES]],
        )
    return top.action()


def best_guess(matches: list[OpenMatch]) -> OpenMatch | None:
    maybes = [m for m in matches if MAYBE_SCORE <= m.score < SURE_SCORE]
    return max(maybes, key=lambda m: m.score, default=None)


def not_found(target: str, ctx: PluginContext, guess: OpenMatch | None) -> Response:
    """Rien de sûr : suggestion, sinon proposition de recherche web."""
    if guess is not None:
        return confirm(ctx.tr("open.did_you_mean", target=target, label=guess.label),
                       remembered(guess, target, ctx))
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
             "démarre {target}", "démarrer {target}", "affiche {target}",
             "ouvre-moi {target}", "lance-moi {target}"),
            ("open {target}", "launch {target}", "start {target}", "run {target}",
             "bring up {target}"),
        ),
    )

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        target = params["target"]
        ranked: list[tuple[int, OpenMatch]] = []
        for rank, plugin in enumerate(ctx.plugins):
            if plugin is self:
                continue
            ranked.extend((rank, match) for match in plugin.resolve_open(target, ctx))
            # Réponse parfaite (et apprise ou non) : inutile de chercher plus loin
            # (la recherche de fichiers est la plus lente, et vient en dernier).
            if any(m.score >= PERFECT_SCORE for _, m in ranked):
                break

        learned = learned_match([m for _, m in ranked], target, ctx)
        if learned is not None:
            return learned.action()
        sure = [(rank, m) for rank, m in ranked if m.score >= SURE_SCORE]
        if sure:
            top = max(m.score for _, m in sure)
            contenders = [(rank, m) for rank, m in sure if top - m.score < TIE_MARGIN]
            first = min(rank for rank, _ in contenders)
            response = pick([m for rank, m in contenders if rank == first], target, ctx)
            if response is not None:
                return response
        return not_found(target, ctx, best_guess([m for _, m in ranked]))
