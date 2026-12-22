"""Recherche de fichiers.

1. Index de Windows Search (ADO / OLE DB) sur tout le disque C: : rapide, et
   ne voit que les emplacements indexés (dossiers perso par défaut).
2. Repli si le service est arrêté : parcours limité des dossiers perso
   (temps et nombre d'éléments plafonnés).

Les fichiers système (Windows, Program Files, AppData…) sont masqués sauf
demande explicite (« partout », « système »). Les dossiers interdits ne sont
jamais renvoyés, ni même parcourus. Aucun chemin n'est jamais journalisé.
"""

from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

from rapidfuzz import fuzz

from willow.brain.normalize import normalize_text
from willow.core import forbidden

log = logging.getLogger("willow.files")

INDEX_LIMIT = 300
SCAN_SECONDS = 3.0
SCAN_MAX_ENTRIES = 60_000
SCAN_MAX_DEPTH = 8

# Mots qui ne font pas partie du nom cherché.
STOPWORDS = {
    "mon", "ma", "mes", "ton", "ta", "tes", "notre", "nos", "votre", "vos", "le", "la", "les",
    "l", "de", "du", "des", "d", "un", "une", "et", "sur", "dans", "pour", "fichier",
    "fichiers", "document", "documents", "my", "the", "a", "an", "of", "file", "files",
    "document", "your", "our", "for", "and", "in", "on", "called", "named", "appele",
    "appelee", "nomme", "nommee",
}
# Demande explicite d'inclure les fichiers système.
EVERYWHERE_WORDS = {"partout", "systeme", "everywhere", "system"}
# Mots qui indiquent un type de fichier plutôt qu'un nom.
TYPE_WORDS = {
    "pdf": {".pdf"},
    "word": {".doc", ".docx", ".odt", ".rtf"},
    "excel": {".xls", ".xlsx", ".xlsm", ".csv", ".ods"},
    "tableur": {".xls", ".xlsx", ".xlsm", ".csv", ".ods"},
    "powerpoint": {".ppt", ".pptx", ".odp"},
    "photo": {".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp", ".bmp"},
    "photos": {".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp", ".bmp"},
    "image": {".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp", ".bmp", ".svg"},
    "images": {".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp", ".bmp", ".svg"},
    "picture": {".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp", ".bmp"},
    "pictures": {".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp", ".bmp"},
    "video": {".mp4", ".mov", ".mkv", ".avi", ".wmv", ".webm"},
    "videos": {".mp4", ".mov", ".mkv", ".avi", ".wmv", ".webm"},
    "zip": {".zip", ".rar", ".7z"},
    "archive": {".zip", ".rar", ".7z"},
    "txt": {".txt", ".md"},
}
# « report.docx », « budget xlsx » : une extension connue indique le type.
KNOWN_EXTENSIONS = set().union(*TYPE_WORDS.values()) | {
    ".mp3", ".wav", ".flac", ".m4a", ".json", ".py", ".html", ".xml", ".exe", ".msi",
    ".iso", ".psd", ".svg", ".epub",
}
SYNONYMS = [
    {"cv", "resume", "curriculum"},
    {"facture", "factures", "invoice", "invoices"},
    {"photo", "photos", "image", "images", "picture", "pictures"},
    {"devis", "quote", "quotation"},
    {"contrat", "contract"},
]
# Jamais proposés : raccourcis, fichiers techniques et temporaires.
IGNORED_EXTENSIONS = {
    ".lnk", ".url", ".ini", ".tmp", ".db", ".dat", ".sys", ".dll", ".log", ".pak", ".bin",
    ".so", ".pyc", ".pyd", ".manifest", ".cat", ".mui", ".cab", ".msp", ".dmp", ".etl",
    ".lock", ".cache", ".idx", ".sig", ".asar", ".node", ".jar", ".class", ".obj", ".pdb",
    ".lib", ".a", ".o", ".blob", ".vdf", ".acf", ".bak", ".old", ".swp", ".crdownload",
    ".part",
}
# Fichiers « de l'utilisateur » : les seuls que « ouvre X » propose (sans « le fichier »).
DOCUMENT_EXTENSIONS = (KNOWN_EXTENSIONS | {
    ".odt", ".rtf", ".md", ".csv", ".ods", ".odp", ".mkv", ".m4a", ".ogg", ".epub",
}) - {".exe", ".msi", ".iso", ".json", ".py", ".html", ".xml"}
IGNORED_NAMES = {"desktop.ini", "thumbs.db"}


@dataclass(frozen=True)
class FileHit:
    path: str
    is_folder: bool = False
    modified: datetime | None = None

    @property
    def name(self) -> str:
        return ntpath_basename(self.path)

    @property
    def stem(self) -> str:
        return self.name if self.is_folder else os.path.splitext(self.name)[0]

    @property
    def extension(self) -> str:
        return "" if self.is_folder else os.path.splitext(self.name)[1].lower()


def ntpath_basename(path: str) -> str:
    return re.split(r"[\\/]", path.rstrip("\\/"))[-1]


@dataclass
class FileQuery:
    words: list[str]  # mots du nom, tels qu'écrits (minuscules)
    types: set[str]  # extensions acceptées (vide : toutes)
    everywhere: bool = False

    @property
    def groups(self) -> list[set[str]]:
        """Pour chaque mot : ses variantes (sans accents, synonymes)."""
        result = []
        for word in self.words:
            plain = normalize_text(word)
            variants = {word, plain}
            for group in SYNONYMS:
                if plain in group:
                    variants |= group
            result.append({v for v in variants if v})
        return result


def parse_query(text: str) -> FileQuery:
    raw = re.findall(r"[\w][\w\-]*", text.lower())
    words, types, everywhere = [], set(), False
    for word in raw:
        plain = normalize_text(word)
        if plain in EVERYWHERE_WORDS:
            everywhere = True
        elif plain in TYPE_WORDS:
            types |= TYPE_WORDS[plain]  # « mes photos de vacances » : images, mot « vacances »
        elif "." + plain in KNOWN_EXTENSIONS:
            types.add("." + plain)
        elif plain not in STOPWORDS:
            words.append(word)
    return FileQuery(words, types, everywhere)


# --- Classement -------------------------------------------------------------------


def user_home() -> str:
    return os.environ.get("USERPROFILE") or str(Path.home())


def personal_folders() -> list[str]:
    home = user_home()
    names = ("Desktop", "Bureau", "Documents", "Downloads", "Téléchargements", "Pictures",
             "Images", "Music", "Musique", "Videos", "Vidéos", "OneDrive")
    folders = [os.path.join(home, n) for n in names]
    onedrive = os.environ.get("OneDrive")
    if onedrive:
        folders.append(onedrive)
    return folders


def system_folders() -> list[str]:
    windir = os.environ.get("SystemRoot", r"C:\Windows")
    return [
        windir,
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("ProgramData", r"C:\ProgramData"),
        r"C:\$Recycle.Bin",
    ]


def is_system_path(path: str) -> bool:
    if forbidden.is_forbidden(path, system_folders()):
        return True
    parts = {p.lower() for p in re.split(r"[\\/]", path)}
    return "appdata" in parts or any(p.startswith(".") for p in parts if p not in (".", ".."))


def _tokens(text: str) -> list[str]:
    return normalize_text(text.replace("_", " ").replace(".", " ")).split()


def coverage(query: FileQuery, hit: FileHit) -> float:
    """Part des mots cherchés présents dans le nom (début de mot, ou dans un mot collé)."""
    groups = query.groups
    if not groups:
        return 1.0
    tokens = _tokens(hit.stem)
    compact = "".join(tokens)
    found = 0
    for group in groups:
        variants = {normalize_text(v) for v in group}
        if any(t.startswith(v) for v in variants for t in tokens) or any(
            len(v) >= 4 and v in compact for v in variants
        ):
            found += 1
    return found / len(groups)


def score_hit(query: FileQuery, hit: FileHit) -> float:
    """0 à 100 : 100 si le nom est exactement la demande."""
    cover = coverage(query, hit)
    if cover < 1:
        return 50 * cover
    wanted = " ".join(normalize_text(w) for w in query.words)
    if not wanted:
        return 85.0
    return 85 + 15 * fuzz.ratio(wanted, " ".join(_tokens(hit.stem))) / 100


def acceptable(hit: FileHit, query: FileQuery, forbidden_folders: list[str]) -> bool:
    name = hit.name.lower()
    if name in IGNORED_NAMES or name.startswith("~$") or hit.extension in IGNORED_EXTENSIONS:
        return False
    if forbidden.is_forbidden(hit.path, forbidden_folders):
        return False
    if not query.everywhere and is_system_path(hit.path):
        return False
    if query.types and not hit.is_folder and hit.extension not in query.types:
        return False
    return True


def is_personal(path: str) -> bool:
    return forbidden.is_forbidden(path, personal_folders())


def rank(hits: Iterable[FileHit], query: FileQuery, forbidden_folders: list[str],
         boost: Callable[[str], float] = lambda path: 0.0) -> list[tuple[FileHit, float]]:
    """Fichiers retenus, meilleurs d'abord : nom complet, puis dossiers perso, puis note."""
    personal = personal_folders()
    seen, scored = set(), []
    for hit in hits:
        key = hit.path.lower()
        if key in seen or not acceptable(hit, query, forbidden_folders):
            continue
        seen.add(key)
        score = score_hit(query, hit)
        if score >= 85:
            score += boost(hit.path)
        scored.append((hit, score, forbidden.is_forbidden(hit.path, personal)))
    scored.sort(key=lambda s: (
        s[1] < 85,  # tous les mots présents d'abord
        not s[2],  # dossiers perso d'abord
        -int(s[1] // 5),  # ressemblance proche : le plus récent d'abord
        -(s[0].modified.timestamp() if s[0].modified else 0),
    ))
    return [(hit, score) for hit, score, _ in scored]


# --- Index Windows Search ------------------------------------------------------------


class SearchUnavailable(Exception):
    """Service Windows Search arrêté ou absent."""


def _sql_word(word: str) -> str:
    """Mot sûr pour une requête : lettres, chiffres, tiret (aucune apostrophe, aucun guillemet)."""
    return re.sub(r"[^\w\-]", "", word)


def build_sql(query: FileQuery, limit: int = INDEX_LIMIT) -> str:
    conditions = ["SCOPE='file:C:/'"]
    for group in query.groups:
        alternatives = []
        for variant in sorted(group):
            word = _sql_word(variant)
            if len(word) >= 2:
                alternatives.append(f"CONTAINS(System.FileName, '\"{word}*\"')")
                alternatives.append(f"System.FileName LIKE '%{word}%'")
        if alternatives:
            conditions.append("(" + " OR ".join(alternatives) + ")")
    if query.types and not query.words:
        exts = " OR ".join(f"System.FileExtension = '.{_sql_word(e[1:])}'"
                           for e in sorted(query.types))
        conditions.append(f"({exts})")
    return (f"SELECT TOP {int(limit)} System.ItemUrl, System.ItemType, "
            f"System.DateModified FROM SYSTEMINDEX WHERE " + " AND ".join(conditions))


def path_from_url(url) -> str:
    """« file:C:/Users/Léa/CV.pdf » → vrai chemin.

    Surtout pas System.ItemPathDisplay : il est traduit (« Utilisateurs » pour
    « Users » sur un Windows français), donc impossible à ouvrir et invisible
    pour les dossiers interdits. L'adresse n'est pas encodée (pas de %20)."""
    if not url or not str(url).lower().startswith("file:"):
        return ""
    return str(url)[5:].replace("/", "\\")


def search_index(query: FileQuery) -> list[FileHit]:
    """Interroge l'index de Windows Search. Lève SearchUnavailable."""
    try:
        import pythoncom
        import win32com.client
    except ImportError as exc:
        raise SearchUnavailable from exc
    pythoncom.CoInitialize()
    try:
        conn = win32com.client.Dispatch("ADODB.Connection")
        conn.CommandTimeout = 5
        conn.Open("Provider=Search.CollatorDSO;Extended Properties='Application=Windows';")
        rs = win32com.client.Dispatch("ADODB.Recordset")
        rs.Open(build_sql(query), conn)
        hits = []
        while not rs.EOF:
            path = path_from_url(rs.Fields.Item(0).Value)
            kind = rs.Fields.Item(1).Value or ""
            modified = rs.Fields.Item(2).Value
            if path:
                hits.append(FileHit(path, str(kind).lower() == "directory",
                                    _to_datetime(modified)))
            rs.MoveNext()
        rs.Close()
        conn.Close()
        return hits
    except Exception as exc:  # pywintypes.com_error : service arrêté, requête refusée…
        raise SearchUnavailable(type(exc).__name__) from exc
    finally:
        pythoncom.CoUninitialize()


def _to_datetime(value) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(value.timestamp())
    except (AttributeError, OSError, ValueError, OverflowError):
        return None


# --- Repli : parcours limité -------------------------------------------------------------


def scan_folders(query: FileQuery, roots: list[str], forbidden_folders: list[str],
                 seconds: float = SCAN_SECONDS, max_entries: int = SCAN_MAX_ENTRIES
                 ) -> list[FileHit]:
    """Parcourt les dossiers perso (sans entrer dans les dossiers interdits)."""
    deadline = time.monotonic() + seconds
    hits, count = [], 0
    for root in dict.fromkeys(r for r in roots if os.path.isdir(r)):
        if forbidden.is_forbidden(root, forbidden_folders):
            continue
        base_depth = root.rstrip("\\/").count(os.sep)
        for dirpath, dirnames, filenames in os.walk(root):
            # Élagage : dossiers interdits, cachés, techniques, trop profonds.
            dirnames[:] = [
                d for d in dirnames
                if not d.startswith((".", "$")) and d.lower() not in ("node_modules", "appdata")
                and not forbidden.is_forbidden(os.path.join(dirpath, d), forbidden_folders)
                and dirpath.count(os.sep) - base_depth < SCAN_MAX_DEPTH
            ]
            for name, is_folder in [(d, True) for d in dirnames] + [(f, False) for f in filenames]:
                count += 1
                hit = FileHit(os.path.join(dirpath, name), is_folder)
                if coverage(query, hit) == 1:
                    hits.append(hit)
            if count > max_entries or time.monotonic() > deadline:
                log.info("Parcours de repli arrêté (%d éléments)", count)
                return hits
    return hits


class FileSearch:
    def __init__(self, index: Callable[[FileQuery], list[FileHit]] | None = None,
                 scan: Callable[[FileQuery, list[str]], list[FileHit]] | None = None):
        # Recherche du nom au moment de l'appel : les tests peuvent la remplacer.
        self._index = index or (lambda query: search_index(query))
        self._scan = scan or (lambda q, folders: scan_folders(q, personal_folders(), folders))

    def search(self, query: FileQuery, forbidden_folders: list[str]) -> list[FileHit]:
        started = time.monotonic()
        try:
            hits = self._index(query)
            source = "index"
        except SearchUnavailable as exc:
            log.warning("Windows Search indisponible (%s) : parcours de repli", exc)
            hits = self._scan(query, forbidden_folders)
            source = "repli"
        log.info("Recherche de fichiers (%s) : %d résultats bruts en %.2f s",
                 source, len(hits), time.monotonic() - started)
        return hits
