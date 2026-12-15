"""Traductions FR/EN, déclinées selon la personnalité.

Les textes sont dans willow/i18n/<langue>.json. Une entrée est soit un texte,
soit un objet par ton (« sober », « butler », « casual ») ; « sober » sert de
repli si un ton manque. Les paramètres s'écrivent {nom} dans le texte.

Si une clé manque dans la langue choisie, on prend l'anglais, puis le
français, puis la clé elle-même (et on le signale dans le journal).
"""

from __future__ import annotations

import ctypes
import json
import logging
from functools import cache
from pathlib import Path

log = logging.getLogger("willow.i18n")

LANGUAGES = ("fr", "en")
TONES = ("sober", "butler", "casual")
DEFAULT_TONE = "sober"
I18N_DIR = Path(__file__).resolve().parent.parent / "i18n"

_LANG_FRENCH = 0x0C  # identifiant de langue principale Windows pour le français


def system_language() -> str:
    """Langue de l'interface Windows : « fr » si elle est française, sinon « en »."""
    try:
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    except (AttributeError, OSError):
        return "en"
    return "fr" if lang_id & 0x3FF == _LANG_FRENCH else "en"


def resolve_language(setting: str) -> str:
    """Traduit le réglage « auto » / « fr » / « en » en langue réelle."""
    return setting if setting in LANGUAGES else system_language()


@cache
def _catalog(language: str) -> dict:
    path = I18N_DIR / f"{language}.json"
    return json.loads(path.read_text(encoding="utf-8"))


class Translator:
    """Donne le texte d'une clé dans la langue et le ton courants."""

    def __init__(self, language: str = "fr", tone: str = DEFAULT_TONE):
        self.language = language if language in LANGUAGES else "en"
        self.tone = tone if tone in TONES else DEFAULT_TONE
        self._missing: set[str] = set()

    def tr(self, key: str, **params) -> str:
        for language in (self.language, "en", "fr"):
            entry = _catalog(language).get(key)
            if entry is not None:
                break
        else:
            if key not in self._missing:
                self._missing.add(key)
                log.warning("Texte manquant : %s", key)
            return key

        if isinstance(entry, dict):
            entry = entry.get(self.tone) or entry.get(DEFAULT_TONE) or key
        try:
            return entry.format(**params) if params else entry
        except (KeyError, IndexError, ValueError):
            log.warning("Paramètres invalides pour le texte %s", key)
            return entry
