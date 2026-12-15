"""Plugin Sites web : « ouvre YouTube », « va sur lemonde.fr »,
« cherche recette crêpes », « cherche chat drôle sur YouTube ».

Les sites connus et les adresses (« lemonde.fr ») s'ouvrent dans le
navigateur par défaut ; le reste devient une recherche web. Willow n'envoie
rien lui-même sur le réseau : c'est le navigateur qui ouvre la page.
"""

from __future__ import annotations

import logging
import re
import webbrowser
from typing import Callable
from urllib.parse import quote_plus

from rapidfuzz import fuzz

from willow.brain.normalize import normalize_text
from willow.plugins.base import (
    IntentSpec,
    OpenMatch,
    Plugin,
    PluginContext,
    Response,
    error,
    silent,
)

log = logging.getLogger("willow.web")

GOOGLE_SEARCH = "https://www.google.com/search?q={}"
YOUTUBE_SEARCH = "https://www.youtube.com/results?search_query={}"

# Nom affiché → (adresse, autres noms possibles)
KNOWN_SITES: dict[str, tuple[str, tuple[str, ...]]] = {
    "YouTube": ("https://www.youtube.com", ("you tube", "yt")),
    "YouTube Music": ("https://music.youtube.com", ()),
    "Google": ("https://www.google.com", ()),
    "Gmail": ("https://mail.google.com", ("google mail", "mes mails", "mes e-mails")),
    "Google Maps": ("https://maps.google.com", ("maps", "google map", "carte")),
    "Google Drive": ("https://drive.google.com", ("drive",)),
    "Google Traduction": ("https://translate.google.com", ("google translate", "traducteur", "traduction", "translate")),
    "Netflix": ("https://www.netflix.com", ()),
    "Disney+": ("https://www.disneyplus.com", ("disney plus", "disney")),
    "Prime Video": ("https://www.primevideo.com", ("amazon prime video", "amazon prime")),
    "Twitch": ("https://www.twitch.tv", ()),
    "Wikipédia": ("https://www.wikipedia.org", ("wikipedia", "wiki")),
    "Facebook": ("https://www.facebook.com", ("fb",)),
    "Messenger": ("https://www.messenger.com", ()),
    "Instagram": ("https://www.instagram.com", ("insta",)),
    "X (Twitter)": ("https://x.com", ("twitter", "x")),
    "TikTok": ("https://www.tiktok.com", ("tik tok",)),
    "Reddit": ("https://www.reddit.com", ()),
    "Pinterest": ("https://www.pinterest.com", ()),
    "LinkedIn": ("https://www.linkedin.com", ()),
    "WhatsApp Web": ("https://web.whatsapp.com", ("whatsapp", "whats app")),
    "Discord": ("https://discord.com/app", ()),
    "Spotify": ("https://open.spotify.com", ()),
    "Deezer": ("https://www.deezer.com", ()),
    "Amazon": ("https://www.amazon.fr", ()),
    "Leboncoin": ("https://www.leboncoin.fr", ("le bon coin",)),
    "GitHub": ("https://github.com", ("git hub",)),
    "ChatGPT": ("https://chatgpt.com", ("chat gpt",)),
    "Claude": ("https://claude.ai", ()),
    "Outlook": ("https://outlook.live.com", ("hotmail",)),
    "Canva": ("https://www.canva.com", ()),
    "Notion": ("https://www.notion.so", ()),
    "Le Monde": ("https://www.lemonde.fr", ("lemonde",)),
    "Météo-France": ("https://meteofrance.com", ("meteo france", "la meteo", "meteo")),
    "Allociné": ("https://www.allocine.fr", ("allocine",)),
}

# Une adresse tapée telle quelle : « lemonde.fr », « www.site.com/page ».
_DOMAIN = re.compile(
    r"^(?:https?://)?(?:[a-z0-9-]+\.)+(?P<tld>[a-z]{2,24})(?:[/?#]\S*)?$", re.IGNORECASE
)
COMMON_TLDS = frozenset(
    "com fr org net io be ch ca de uk eu gg tv app dev co me info edu gov ai es it nl pt "
    "us xyz site online shop blog".split()
)

SITE_WORDS = ("le site", "site", "la page", "page", "the website", "website", "the site", "www")


def as_url(text: str) -> str | None:
    """« lemonde.fr » → « https://lemonde.fr ». None si ce n'est pas une adresse web."""
    candidate = text.strip().strip("«»\"'")
    match = _DOMAIN.match(candidate)
    if not match or match.group("tld").lower() not in COMMON_TLDS:
        return None  # « notes.txt » n'est pas un site
    if not candidate.lower().startswith(("http://", "https://")):
        candidate = "https://" + candidate
    return candidate


def _clean_site_name(text: str) -> str:
    norm = normalize_text(text)
    for word in SITE_WORDS:
        if norm.startswith(word + " "):
            norm = norm[len(word) + 1:]
    return norm


def match_known_sites(text: str) -> list[tuple[str, str, float]]:
    """Sites connus qui ressemblent au texte : (nom, adresse, score), triés."""
    wanted = _clean_site_name(text)
    if not wanted:
        return []
    results = []
    for name, (url, aliases) in KNOWN_SITES.items():
        names = [normalize_text(name), *(normalize_text(a) for a in aliases)]
        score = max(100.0 if wanted == n else fuzz.ratio(wanted, n) for n in names)
        if len(wanted) < 4 and score < 100:
            score = 0.0  # « yt », « x » : seulement si exact
        if score > 0:
            results.append((name, url, score))
    results.sort(key=lambda r: -r[2])
    return results[:3]


class WebPlugin(Plugin):
    id = "web"
    help_key = "help.web"
    intents = (
        IntentSpec(
            "web.open",
            ("ouvre le site {site}", "va sur {site}", "aller sur {site}", "va sur le site {site}",
             "ouvre la page {site}", "ouvre le site web {site}"),
            ("go to {site}", "open the website {site}", "open website {site}",
             "open the site {site}", "visit {site}"),
        ),
        IntentSpec(
            "web.search",
            ("cherche {query}", "recherche {query}", "chercher {query}", "rechercher {query}",
             "cherche {query} sur internet", "cherche {query} sur le web",
             "cherche {query} sur google", "cherche sur internet {query}",
             "cherche sur google {query}", "fais une recherche sur {query}", "google {query}"),
            ("search {query}", "search for {query}", "look up {query}", "google {query}",
             "search the web for {query}", "search {query} on google",
             "search {query} on the web"),
        ),
        IntentSpec(
            "web.youtube",
            ("cherche {query} sur youtube", "recherche {query} sur youtube",
             "mets {query} sur youtube", "cherche sur youtube {query}"),
            ("search {query} on youtube", "search youtube for {query}",
             "play {query} on youtube", "look up {query} on youtube"),
        ),
    )

    def __init__(self, opener: Callable[[str], object] | None = None):
        self._open_url = opener or (lambda url: webbrowser.open(url))

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        if intent == "web.open":
            site = params["site"]
            url = as_url(site)
            if url is None:
                known = [m for m in match_known_sites(site) if m[2] >= 85]
                url = known[0][1] if known else None
            # Site inconnu : recherche web (cahier des charges).
            return self.open_url(url, ctx) if url else self.search(site, ctx)
        if intent == "web.search":
            return self.search(params["query"], ctx)
        if intent == "web.youtube":
            return self.open_url(YOUTUBE_SEARCH.format(quote_plus(params["query"])), ctx)
        raise ValueError(f"Intention inconnue : {intent}")

    def resolve_open(self, target: str, ctx: PluginContext) -> list[OpenMatch]:
        url = as_url(target)
        if url is not None:
            return [OpenMatch(target.strip(), 100.0, lambda: self.open_url(url, ctx))]
        return [
            OpenMatch(name, score, lambda url=url: self.open_url(url, ctx))
            for name, url, score in match_known_sites(target)
        ]

    def search(self, query: str, ctx: PluginContext) -> Response:
        return self.open_url(GOOGLE_SEARCH.format(quote_plus(query.strip())), ctx)

    def open_url(self, url: str, ctx: PluginContext) -> Response:
        if not url.lower().startswith(("https://", "http://")):
            raise ValueError(f"Adresse refusée : {url!r}")  # jamais file:, javascript:…
        try:
            opened = self._open_url(url)
        except Exception:
            log.exception("Ouverture du navigateur impossible")
            return error(ctx.tr("web.open_failed"))
        if opened is False:
            return error(ctx.tr("web.open_failed"))
        return silent()
