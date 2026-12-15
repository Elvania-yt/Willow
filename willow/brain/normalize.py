"""Découpage et normalisation du texte des commandes.

Chaque mot garde sa position dans le texte d'origine : ainsi un paramètre
(« ouvre la Facture de Mars ») est rendu tel que l'utilisateur l'a écrit,
accents et majuscules compris, même si la comparaison se fait sans eux.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_WORD = re.compile(r"\w+", re.UNICODE)

# Petits mots ignorés dans la comparaison (ils restent dans les paramètres).
STOPWORDS = frozenset(
    {
        "le", "la", "les", "l", "un", "une", "des", "de", "du", "d", "a", "au", "aux",
        "the", "an", "to", "of",
    }
)

# Formules de politesse ignorées partout.
POLITE = (
    ("s", "il", "te", "plait"),
    ("s", "il", "vous", "plait"),
    ("stp",),
    ("svp",),
    ("please",),
    ("pls",),
)

# Débuts de phrase ignorés (« peux-tu ouvrir Spotify »).
LEADING = (
    ("est", "ce", "que", "tu", "peux"),
    ("est", "ce", "que", "tu", "pourrais"),
    ("je", "veux", "que", "tu"),
    ("j", "aimerais", "que", "tu"),
    ("tu", "peux"),
    ("peux", "tu"),
    ("pourrais", "tu"),
    ("can", "you"),
    ("could", "you"),
    ("would", "you"),
    ("i", "want", "you", "to"),
    ("hey",),
    ("ok",),
    ("okay",),
)


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def normalize_word(word: str) -> str:
    return strip_accents(word.lower())


@dataclass(frozen=True)
class Token:
    norm: str  # forme comparée : minuscules, sans accents
    start: int  # position dans le texte d'origine
    end: int


def tokenize(text: str) -> list[Token]:
    return [Token(normalize_word(m.group()), m.start(), m.end()) for m in _WORD.finditer(text)]


def _remove_sequence(tokens: list[Token], sequence: tuple[str, ...], anywhere: bool) -> list[Token]:
    size = len(sequence)
    i = 0
    result = list(tokens)
    while i <= len(result) - size:
        if tuple(t.norm for t in result[i:i + size]) == sequence:
            # On ne vide jamais complètement la phrase (« ok » seul reste « ok »).
            if len(result) > size:
                del result[i:i + size]
                continue
        if not anywhere:
            break
        i += 1
    return result


def clean_tokens(tokens: list[Token]) -> list[Token]:
    """Retire politesse et débuts de phrase de convenance."""
    for sequence in POLITE:
        tokens = _remove_sequence(tokens, sequence, anywhere=True)
    changed = True
    while changed:  # « ok peux-tu… » : plusieurs débuts à la suite
        changed = False
        for sequence in LEADING:
            new = _remove_sequence(tokens, sequence, anywhere=False)
            if len(new) != len(tokens):
                tokens, changed = new, True
    return tokens


def content_tokens(tokens: list[Token]) -> list[Token]:
    """Tokens sans les petits mots, sauf si la phrase n'est faite que de ceux-ci."""
    kept = [t for t in tokens if t.norm not in STOPWORDS]
    return kept or tokens


def normalize_text(text: str) -> str:
    """Forme comparable d'une phrase entière (pour les tests et les suggestions)."""
    return " ".join(t.norm for t in tokenize(text))
