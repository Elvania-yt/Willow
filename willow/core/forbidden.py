"""Dossiers interdits.

Ils sont exclus de toutes les recherches, ne figurent jamais dans
l'historique, et leurs chemins sont masqués dans le journal (filet de
sécurité : les plugins n'écrivent déjà pas de chemins de fichiers).
"""

from __future__ import annotations

import logging
import ntpath
import re
from typing import Iterable

SETTING = "files.forbidden_folders"
MASK = "[dossier interdit]"


def normalize(path: str) -> str:
    """Forme comparable : absolue, antislashs, minuscules, sans antislash final."""
    path = str(path).strip().strip('"')
    if not path:
        return ""
    norm = ntpath.normcase(ntpath.normpath(ntpath.abspath(path)))
    if norm.endswith("\\") and not re.fullmatch(r"[a-z]:\\", norm):
        norm = norm.rstrip("\\")
    return norm


def is_inside(path: str, folder: str) -> bool:
    """path est-il folder ou dans folder ? (« C:\\Perso2 » n'est pas dans « C:\\Perso »)"""
    path, folder = normalize(path), normalize(folder)
    if not path or not folder:
        return False
    if path == folder:
        return True
    prefix = folder if folder.endswith("\\") else folder + "\\"
    return path.startswith(prefix)


def is_forbidden(path: str, folders: Iterable[str]) -> bool:
    return any(is_inside(path, folder) for folder in folders)


def mentions_forbidden(text: str, folders: Iterable[str]) -> bool:
    """Le texte contient-il un chemin situé dans un dossier interdit ?"""
    folders = list(folders)
    return _pattern(folders).search(text) is not None if _clean(folders) else False


def is_absolute(path: str) -> bool:
    return bool(re.match(r"^(?:[a-zA-Z]:[\\/]|\\\\)", str(path).strip().strip('"')))


def touches_forbidden(text: str, folders: Iterable[str]) -> bool:
    """Chemin (absolu) dans un dossier interdit, ou texte qui en cite un."""
    folders = list(folders)
    if not _clean(folders):
        return False
    return (is_absolute(text) and is_forbidden(text, folders)) or mentions_forbidden(text, folders)


def redact(text: str, folders: Iterable[str]) -> str:
    folders = _clean(list(folders))
    if not folders or not text:
        return text
    return _pattern(folders).sub(MASK, text)


def _clean(folders: Iterable[str]) -> list[str]:
    return [f for f in (normalize(f) for f in folders) if f]


def _pattern(folders: Iterable[str]) -> re.Pattern:
    alternatives = []
    for folder in sorted(_clean(folders), key=len, reverse=True):
        # « C:\Perso » ou « C:/Perso », suivi de la fin du chemin (jusqu'au guillemet,
        # à l'apostrophe ou au retour à la ligne), mais pas « C:\Perso2 ».
        escaped = re.escape(folder.rstrip("\\")).replace(r"\\", r"[\\/]+")
        alternatives.append(escaped + r"(?:[\\/][^\"'\r\n]*)?(?![^\\/\s\"'])")
    return re.compile("|".join(alternatives), re.IGNORECASE)


class RedactingFilter(logging.Filter):
    """Masque les chemins des dossiers interdits dans chaque ligne du journal."""

    def __init__(self, folders_getter):
        super().__init__()
        self._folders = folders_getter

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            folders = list(self._folders() or [])
        except Exception:
            return True
        if not folders:
            return True
        message = record.getMessage()
        redacted = redact(message, folders)
        if redacted != message:
            record.msg, record.args = redacted, None
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact(record.exc_text, folders)
        return True
