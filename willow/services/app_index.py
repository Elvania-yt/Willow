"""Index des applis installées et recherche approximative par nom.

Source principale : le dossier virtuel shell:AppsFolder, qui liste tout ce
que montre le menu Démarrer (applis classiques, applis du Store, jeux Steam).
Repli : les raccourcis .lnk / .url du menu Démarrer.

L'index est construit en arrière-plan au démarrage, puis reconstruit quand
une recherche ne trouve rien de sûr et qu'il date un peu (appli installée
entre-temps).
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from rapidfuzz import fuzz

from willow.brain.normalize import normalize_text

log = logging.getLogger("willow.apps")

REFRESH_AFTER = 600.0  # secondes avant de pouvoir reconstruire l'index

# Entrées du menu Démarrer qui ne sont pas des applis à ouvrir.
EXCLUDED_WORDS = frozenset(
    {
        "uninstall", "uninstaller", "desinstaller", "desinstallation", "readme",
        "documentation", "manual", "manuel", "license", "licence", "website", "help",
    }
)
EXCLUDED_EXTENSIONS = (".chm", ".pdf", ".txt", ".rtf", ".htm", ".html", ".hlp")
EXCLUDED_PHRASES = ("release notes", "read me", "site web", "online documentation", "notes de version")

# Synonymes FR ↔ EN des applis Windows courantes (formes normalisées).
SYNONYMS: dict[str, tuple[str, ...]] = {
    "calculator": ("calculatrice",),
    "calculatrice": ("calculator",),
    "calc": ("calculatrice", "calculator"),
    "notepad": ("bloc notes",),
    "bloc notes": ("notepad",),
    "settings": ("parametres",),
    "parametres windows": ("parametres", "settings"),
    "parametres": ("settings",),
    "explorer": ("explorateur de fichiers", "file explorer"),
    "file explorer": ("explorateur de fichiers",),
    "explorateur": ("explorateur de fichiers", "file explorer"),
    "explorateur de fichiers": ("file explorer",),
    "task manager": ("gestionnaire des taches",),
    "gestionnaire des taches": ("task manager",),
    "control panel": ("panneau de configuration",),
    "panneau de configuration": ("control panel",),
    "cmd": ("invite de commandes", "command prompt"),
    "command prompt": ("invite de commandes",),
    "invite de commandes": ("command prompt",),
    "terminal": ("windows terminal", "terminal"),
    "store": ("microsoft store",),
    "edge": ("microsoft edge",),
    "vscode": ("visual studio code",),
    "vs code": ("visual studio code",),
    "camera": ("camera",),
    "photos": ("photos",),
    "snipping tool": ("outil capture d ecran",),
    "outil capture": ("outil capture d ecran", "snipping tool"),
    "capture d ecran": ("outil capture d ecran", "snipping tool"),
    "horloge": ("horloge", "clock"),
    "clock": ("horloge",),
    "meteo": ("meteo", "weather"),
    "weather": ("meteo",),
}

# Mots qui annoncent une appli sans en faire partie (« l'appli Spotify »).
APP_WORDS = frozenset({"appli", "application", "app", "logiciel", "programme", "program", "jeu", "game"})


@dataclass(frozen=True)
class AppEntry:
    name: str  # nom affiché
    target: str  # identifiant AppsFolder, chemin .lnk/.url, ou lien steam://
    source: str  # « appsfolder » ou « shortcut »

    @property
    def key(self) -> str:
        return app_text(self.name)


def app_text(text: str) -> str:
    """Forme comparable d'un nom d'appli. Les symboles comptent : sans eux,
    « Notepad++ » deviendrait « notepad » et se confondrait avec le Bloc-notes."""
    text = text.replace("+", " plus ").replace("#", " sharp ")
    return normalize_text(text)


def is_excluded(name: str, target: str = "") -> bool:
    if target.lower().endswith(EXCLUDED_EXTENSIONS):
        return True  # aide, documentation, notes de version
    norm = normalize_text(name)
    words = set(norm.split())
    return bool(words & EXCLUDED_WORDS) or any(p in norm for p in EXCLUDED_PHRASES)


def clean_query(query: str) -> str:
    """« l'application Spotify » → « spotify » (forme normalisée)."""
    words = app_text(query).split()
    while len(words) > 1 and words[0] in APP_WORDS | {"l", "le", "la", "the", "mon", "ma", "my"}:
        words.pop(0)
    return " ".join(words)


def score_name(query: str, name: str) -> float:
    """Ressemblance d'une demande et d'un nom d'appli (formes normalisées)."""
    if not query or not name:
        return 0.0
    if query == name:
        return 100.0
    compact_query = query.replace(" ", "")
    n_words = name.split()
    # Nom entier (« bloc note » ↔ « bloc notes »).
    best = fuzz.ratio(query, name)
    # Chaque suite de mots du nom, espaces retirés : « chrome » ↔ « google
    # chrome », « chrom » ↔ « chrome », « 7zip » ↔ « 7 zip file manager ».
    # Chaque mot en trop dans le nom coûte un peu : le nom le plus simple gagne.
    for size in range(1, len(n_words) + 1):
        extra = len(n_words) - size
        for start in range(len(n_words) - size + 1):
            window = "".join(n_words[start:start + size])
            # Mot(s) exact(s) dans un nom plus long : sûr, mais moins qu'un nom identique.
            ratio = 92.0 if window == compact_query else fuzz.ratio(compact_query, window)
            best = max(best, ratio - EXTRA_WORD_COST * extra)
    return best


SYNONYM_PENALTY = 5  # un nom exact doit l'emporter nettement sur un synonyme
EXTRA_WORD_COST = 2  # par mot du nom absent de la demande


def score_with_synonyms(query: str, name: str) -> float:
    best = score_name(query, name)
    for alternative in SYNONYMS.get(query, ()):
        best = max(best, score_name(alternative, name) - SYNONYM_PENALTY)
    return best


def _start_menu_dirs() -> list[Path]:
    dirs = []
    for var in ("PROGRAMDATA", "APPDATA"):
        base = os.environ.get(var)
        if base:
            dirs.append(Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return dirs


def scan_apps_folder() -> list[AppEntry]:
    """Applis du dossier virtuel shell:AppsFolder (nécessite COM)."""
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    try:
        shell = win32com.client.Dispatch("Shell.Application")
        folder = shell.NameSpace("shell:AppsFolder")
        entries = []
        for item in folder.Items():
            name, target = item.Name, item.Path
            if not name or not target:
                continue
            if target.lower().startswith(("http://", "https://")):
                continue  # liens de documentation
            entries.append(AppEntry(name, target, "appsfolder"))
        return entries
    finally:
        pythoncom.CoUninitialize()


def scan_shortcuts() -> list[AppEntry]:
    entries = []
    for directory in _start_menu_dirs():
        if not directory.is_dir():
            continue
        for path in directory.rglob("*"):
            if path.suffix.lower() in (".lnk", ".url"):
                entries.append(AppEntry(path.stem, str(path), "shortcut"))
    return entries


def _desktop_dirs() -> list[Path]:
    """Bureau de l'utilisateur (même déplacé dans OneDrive) et bureau commun."""
    from win32com.shell import shell, shellcon

    return [Path(shell.SHGetFolderPath(0, folder, None, 0))
            for folder in (shellcon.CSIDL_DESKTOPDIRECTORY, shellcon.CSIDL_COMMON_DESKTOPDIRECTORY)]


def scan_desktop_games(directories: list[Path] | None = None) -> list[AppEntry]:
    """Jeux dont le seul raccourci est sur le bureau (Epic, Steam… : fichiers .url
    vers « com.epicgames.launcher:// »). Les liens vers des sites sont ignorés."""
    entries = []
    for directory in directories if directories is not None else _desktop_dirs():
        if not directory.is_dir():
            continue
        for path in directory.glob("*.url"):
            data = path.read_bytes()  # Epic écrit parfois ses raccourcis en UTF-16
            utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
            text = data.decode("utf-16" if utf16 else "utf-8", errors="replace")
            link = re.search(r"^URL=([a-z][a-z0-9+.\-]*)://", text, re.IGNORECASE | re.MULTILINE)
            if link and link.group(1).lower() not in ("http", "https", "file"):
                entries.append(AppEntry(path.stem, str(path), "shortcut"))
    return entries


def build_index() -> list[AppEntry]:
    # shell:AppsFolder contient déjà les raccourcis du menu Démarrer (sous leur
    # nom traduit) : les ajouter en plus créerait des doublons (« File
    # Explorer » / « Explorateur de fichiers »). Ils ne servent qu'en secours.
    entries: list[AppEntry] = []
    try:
        entries = scan_apps_folder()
    except Exception:
        log.exception("Lecture de shell:AppsFolder impossible, repli sur les raccourcis")
    if not entries:
        entries = scan_shortcuts()
    try:
        entries += scan_desktop_games()  # en dernier : ne remplace jamais une appli
    except Exception as exc:
        log.warning("Raccourcis du bureau illisibles (%s)", type(exc).__name__)
    unique: dict[str, AppEntry] = {}
    for entry in entries:
        if not is_excluded(entry.name, entry.target):
            unique.setdefault(entry.key, entry)
    return list(unique.values())


class AppIndex:
    """Index partagé entre threads (préparation au démarrage, commandes)."""

    def __init__(self, builder=build_index, clock=time.monotonic):
        self._builder = builder
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: list[AppEntry] | None = None
        self._built_at = 0.0

    def refresh(self) -> None:
        with self._lock:
            started = self._clock()
            entries = self._builder()
            self._entries = entries
            self._built_at = self._clock()
            log.info("Index des applis : %d applis (%.1f s)", len(entries), self._built_at - started)

    def entries(self) -> list[AppEntry]:
        if self._entries is None:
            self.refresh()
        return list(self._entries or [])

    def is_stale(self) -> bool:
        return self._clock() - self._built_at > REFRESH_AFTER

    def search(self, query: str, limit: int = 5) -> list[tuple[AppEntry, float]]:
        """Meilleures applis pour une demande, triées (score décroissant)."""
        wanted = clean_query(query)
        scored = [(entry, score_with_synonyms(wanted, entry.key)) for entry in self.entries()]
        scored = [s for s in scored if s[1] > 0]
        # À score égal : le nom le plus court (« Word » avant « Word 2016 »).
        scored.sort(key=lambda s: (-s[1], len(s[0].name)))
        return scored[:limit]


def launch(entry: AppEntry) -> None:
    """Ouvre une appli. Lève OSError si Windows refuse."""
    target = entry.target
    if entry.source == "shortcut" or "://" in target:
        os.startfile(target)  # .lnk, .url, steam://…
    else:
        os.startfile(f"shell:AppsFolder\\{target}")
