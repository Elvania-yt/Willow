"""Lecture et écriture des durées (FR et EN).

« 10 minutes », « 10 min », « 1h30 », « 1 h 30 », « 90 secondes »,
« une heure et demie », « une demi-heure », « un quart d'heure »,
« trois quarts d'heure », « 2 hours and 15 minutes », « half an hour »…
"""

from __future__ import annotations

import re

from willow.brain.normalize import normalize_text
from willow.core.numbers import _UNITS, words_to_number

UNIT_SECONDS = {
    "s": 1, "sec": 1, "secs": 1, "seconde": 1, "secondes": 1, "second": 1, "seconds": 1,
    "m": 60, "mn": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
    "h": 3600, "hr": 3600, "hrs": 3600, "heure": 3600, "heures": 3600, "hour": 3600,
    "hours": 3600,
    "jour": 86400, "jours": 86400, "day": 86400, "days": 86400,
    "semaine": 604800, "semaines": 604800, "week": 604800, "weeks": 604800,
}
_SMALLER = {604800: 86400, 86400: 3600, 3600: 60, 60: 1, 1: None}  # « 1 heure 30 » : 30 minutes

# Expressions toutes faites (formes normalisées) → secondes.
_PHRASES = (
    ("trois quarts d heure", 2700),
    ("three quarters of an hour", 2700),
    ("quart d heure", 900),
    ("quarter of an hour", 900),
    ("quarter hour", 900),
    ("demi heure", 1800),
    ("half an hour", 1800),
    ("half hour", 1800),
)

MAX_SECONDS = 24 * 3600


def _prepare(text: str) -> list[str]:
    # La normalisation enlève la ponctuation : on protège « 1,5 » / « 1.5 ».
    text = re.sub(r"(\d)[.,](\d)", r"\1DECIMAL\2", text)
    norm = normalize_text(text).replace("decimal", ".")
    # « 1h30 » → « 1 h 30 », « 10min » → « 10 min »
    norm = re.sub(r"(\d)([a-z])", r"\1 \2", norm)
    norm = re.sub(r"([a-z])(\d)", r"\1 \2", norm)
    return norm.split()


def parse_duration(text: str) -> int | None:
    """Durée en secondes, ou None si le texte n'en contient pas."""
    words = _prepare(text)
    joined = " ".join(words)
    total = 0
    for phrase, seconds in _PHRASES:
        if phrase in joined:
            # « trois quarts d'heure » est déjà compté : on retire la phrase.
            prefix = joined.split(phrase)[0].split()
            if prefix and prefix[-1] in ("un", "une", "a", "an"):
                prefix = prefix[:-1]
            joined = " ".join(prefix + joined.split(phrase, 1)[1].split())
            total += seconds
    words = joined.split()

    pending: float | None = None
    last_unit: int | None = None
    i = 0
    while i < len(words):
        word = words[i]
        if word.replace(".", "", 1).isdigit():
            pending = float(word)
            i += 1
            continue
        if word in ("a", "an") and i + 1 < len(words) and words[i + 1] in UNIT_SECONDS:
            pending = 1.0
            i += 1
            continue
        if word in _UNITS:
            # Nombre en lettres, éventuellement sur plusieurs mots.
            end = i + 1
            while end < len(words) and (words[end] in _UNITS or words[end] in ("et", "and")):
                end += 1
            pending = words_to_number(words[i:end])
            i = end
            continue
        if word in UNIT_SECONDS and (pending is not None or (not total and len(word) > 2)):
            # « hour » seul (« for an hour », l'article a été retiré) vaut 1.
            last_unit = UNIT_SECONDS[word]
            total += (1 if pending is None else pending) * last_unit
            pending = None
            i += 1
            continue
        if word in ("demie", "demi", "half") and last_unit:
            total += last_unit / 2  # « une heure et demie », « an hour and a half »
        elif word in ("quart", "quarter") and last_unit == 3600:
            total += 900  # « deux heures et quart »
        i += 1

    if pending is not None and last_unit and _SMALLER[last_unit]:
        total += pending * _SMALLER[last_unit]  # « 1 heure 30 »
    elif pending is not None and last_unit is None and not total:
        total = pending * 60  # « minuteur 10 » : des minutes
    seconds = round(total)
    return seconds if seconds > 0 else None


def format_duration(seconds: int, language: str) -> str:
    """« 1 h 30 min », « 10 minutes », « 45 secondes » (ou en anglais)."""
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    fr = language == "fr"
    if hours and (minutes or secs):
        return f"{hours} h {minutes:02d}" if fr else f"{hours} h {minutes:02d} min"
    if hours:
        unit = ("heure" if hours == 1 else "heures") if fr else ("hour" if hours == 1 else "hours")
        return f"{hours} {unit}"
    if minutes and secs:
        return f"{minutes} min {secs:02d} s"
    if minutes:
        return f"{minutes} minute{'s' if minutes > 1 else ''}"
    unit = ("seconde" if fr else "second") + ("s" if secs > 1 else "")
    return f"{secs} {unit}"
