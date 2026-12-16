"""Plugin Fichiers : « trouve mon CV », « ouvre la facture de mars ».

Un seul résultat : il est ouvert. Plusieurs : liste dans la barre. Aucun :
on le dit. Les dossiers interdits ne sont jamais proposés, et aucun chemin
n'est écrit dans le journal.
"""

from __future__ import annotations

import logging
import ntpath
import os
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
    silent,
)
from willow.plugins.open import remembered
from willow.services.file_search import (
    DOCUMENT_EXTENSIONS,
    FileHit,
    FileSearch,
    is_personal,
    parse_query,
    rank,
    user_home,
)

log = logging.getLogger("willow.files")

MAX_CHOICES = 6
GOOD_SCORE = 85.0
# Pour « ouvre X » : à ressemblance égale, une appli ou un site passe avant un fichier,
# et un fichier hors des dossiers perso (projet, jeu…) passe après les autres.
OPEN_PENALTY = 5.0
OUTSIDE_PERSONAL_PENALTY = 5.0


class FilesPlugin(Plugin):
    id = "files"
    help_key = "help.files"
    intents = (
        IntentSpec(
            "files.find",
            ("trouve {query}", "trouve-moi {query}", "trouve le fichier {query}", "retrouve {query}", "retrouve-moi {query}",
             "cherche le fichier {query}", "cherche le document {query}",
             "cherche mon fichier {query}", "cherche mon {query}", "cherche ma {query}",
             "cherche mes {query}", "où est mon {query}", "où est ma {query}",
             "où sont mes {query}", "où est le fichier {query}"),
            ("find {query}", "find my {query}", "find the file {query}", "locate {query}",
             "where is my {query}", "where are my {query}", "search for the file {query}",
             "look for my {query}", "find file {query}"),
        ),
        IntentSpec(
            "files.open",
            ("ouvre le fichier {query}", "ouvre le document {query}", "ouvre mon fichier {query}",
             "ouvre mon document {query}", "ouvre les fichiers {query}"),
            ("open the file {query}", "open the document {query}", "open file {query}",
             "open my file {query}", "open document {query}"),
        ),
    )

    def __init__(self, search: FileSearch | None = None,
                 opener: Callable[[str], None] | None = None):
        self.search = search or FileSearch()
        self._open_path = opener or (lambda path: os.startfile(path))

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        text = params["query"]
        query = parse_query(text)
        if not query.words and not query.types:
            return error(ctx.tr("files.need_name"))
        results = self._find(text, ctx)
        good = [(hit, score) for hit, score in results if score >= GOOD_SCORE]
        if not good:
            return self._not_found(text, ctx)
        learned = ctx.learned("choice", text)
        for hit, _ in good:
            if learned and hit.path == learned:
                return self._open(hit, ctx)
        if len(good) == 1:
            return self._open(good[0][0], ctx)
        options = [Choice(match.label, remembered(match, text, ctx))
                   for match in (self._match(hit, score, ctx) for hit, score in good[:MAX_CHOICES])]
        return choices(ctx.tr("files.which", count=len(good), query=text), options)

    def resolve_open(self, target: str, ctx: PluginContext) -> list[OpenMatch]:
        query = parse_query(target)
        if not query.words:
            return []
        matches = []
        for hit, score in self._find(target, ctx):
            if score < GOOD_SCORE or not (hit.is_folder or hit.extension in DOCUMENT_EXTENSIONS):
                continue  # « ouvre chrome » ne doit pas proposer « chrome_100_percent.pak »
            penalty = OPEN_PENALTY + (0 if is_personal(hit.path) else OUTSIDE_PERSONAL_PENALTY)
            matches.append(self._match(hit, score - penalty, ctx))
            if len(matches) == MAX_CHOICES:
                break
        return matches

    def _match(self, hit: FileHit, score: float, ctx: PluginContext) -> OpenMatch:
        # Affiché par nom, retenu par chemin complet (purgeable si le dossier est interdit).
        return OpenMatch(self.label(hit), score, self._opener(hit, ctx), key=hit.path)

    # --- Interne ---------------------------------------------------------------------

    @staticmethod
    def _not_found(text: str, ctx: PluginContext) -> Response:
        """Aucun fichier : peut-être une recherche web (« trouve un restaurant »)."""
        web = ctx.plugin("web")
        if web is not None and hasattr(web, "search"):
            return confirm(ctx.tr("files.not_found_search", query=text),
                           lambda: web.search(text, ctx))
        return error(ctx.tr("files.not_found", query=text))

    def _find(self, text: str, ctx: PluginContext) -> list[tuple[FileHit, float]]:
        query = parse_query(text)
        folders = ctx.forbidden_folders()
        hits = self.search.search(query, folders)
        return rank(hits, query, folders, boost=lambda path: ctx.usage_boost("file", path))

    @staticmethod
    def label(hit: FileHit) -> str:
        """« CV 2026.pdf — Documents\\Admin » : nom, puis dossier (court)."""
        folder = ntpath.dirname(hit.path)
        home = user_home()
        if folder.lower().startswith(home.lower().rstrip("\\") + "\\"):
            folder = folder[len(home.rstrip("\\")) + 1:]
        parts = folder.split("\\")
        if len(parts) > 3:
            folder = "…\\" + "\\".join(parts[-2:])
        return f"{hit.name} — {folder}" if folder else hit.name

    def _opener(self, hit: FileHit, ctx: PluginContext) -> Callable[[], Response]:
        return lambda: self._open(hit, ctx)

    def _open(self, hit: FileHit, ctx: PluginContext) -> Response:
        # Revérifié au moment d'ouvrir : le dossier a pu être interdit entre-temps.
        if ctx.is_forbidden(hit.path):
            return error(ctx.tr("files.not_found", query=hit.stem))
        try:
            self._open_path(hit.path)
        except OSError as exc:
            # Pas de log.exception : le message de Windows contient le chemin.
            log.error("Ouverture d'un fichier impossible (%s, erreur %s)",
                      type(exc).__name__, getattr(exc, "winerror", None) or exc.errno)
            return error(ctx.tr("files.open_failed", name=hit.name))
        log.info("Fichier ouvert")
        ctx.record_use("file", hit.path)
        return silent()
