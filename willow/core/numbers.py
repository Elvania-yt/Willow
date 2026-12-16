"""Lecture des nombres écrits en chiffres ou en lettres (FR et EN).

« 50 », « 50 % », « cinquante », « soixante-quinze », « quatre-vingt-dix »,
« twenty five », « à fond », « la moitié »…
"""

from __future__ import annotations

import re

from willow.brain.normalize import normalize_text

_UNITS = {
    # français
    "zero": 0, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6,
    "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13,
    "quatorze": 14, "quinze": 15, "seize": 16, "vingt": 20, "vingts": 20, "trente": 30,
    "quarante": 40, "cinquante": 50, "soixante": 60, "cent": 100, "cents": 100,
    # anglais
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
    "eighty": 80, "ninety": 90, "hundred": 100,
}
_JOINERS = {"et", "and"}

# Niveaux exprimés par un mot (volume, luminosité).
LEVEL_WORDS = {
    "fond": 100, "max": 100, "maximum": 100, "full": 100, "plein": 100,
    "moitie": 50, "half": 50, "milieu": 50, "middle": 50,
    "min": 0, "minimum": 0, "rien": 0,
}

_DIGITS = re.compile(r"\d+(?:[.,]\d+)?")


def words_to_number(words: list[str]) -> float | None:
    """Nombre formé par une suite de mots (« quatre vingt dix » → 90)."""
    total, seen = 0, False
    i = 0
    while i < len(words):
        word = words[i]
        if word in _JOINERS and seen:
            i += 1
            continue
        if word not in _UNITS:
            break
        value = _UNITS[word]
        # « quatre-vingt(s) » = 80, « deux cents » = 200.
        if word == "quatre" and i + 1 < len(words) and words[i + 1] in ("vingt", "vingts"):
            value, i = 80, i + 1
        elif word in ("cent", "cents", "hundred") and seen and 0 < total < 10:
            total, value = 0, total * 100
        total += value
        seen = True
        i += 1
    return float(total) if seen else None


def parse_number(text: str) -> float | None:
    """Premier nombre du texte, en chiffres ou en lettres."""
    match = _DIGITS.search(text)
    if match:
        return float(match.group().replace(",", "."))
    words = normalize_text(text).split()
    for start in range(len(words)):
        value = words_to_number(words[start:])
        if value is not None:
            return value
    return None


def parse_level(text: str) -> int | None:
    """Niveau de 0 à 100 (volume, luminosité). None si illisible ou hors limites."""
    words = normalize_text(text).split()
    for word in words:
        if word in LEVEL_WORDS:
            return LEVEL_WORDS[word]
    value = parse_number(text)
    if value is None or not 0 <= value <= 100:
        return None
    return round(value)
