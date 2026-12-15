"""Reconnaître un choix dans une liste : « 2 », « le deuxième », « the second »,
« numéro 3 », « le dernier »… ou le nom de l'option (« WordPad »).
"""

from __future__ import annotations

from rapidfuzz import fuzz

from willow.brain.normalize import normalize_text

_ORDINALS: dict[str, int] = {}
for number, words in {
    1: "un une premier premiere 1er 1ere first one",
    2: "deux deuxieme second seconde 2e 2eme two",
    3: "trois troisieme 3e 3eme third three",
    4: "quatre quatrieme 4e 4eme fourth four",
    5: "cinq cinquieme 5e 5eme fifth five",
    6: "six sixieme 6e 6eme sixth",
    7: "sept septieme 7e 7eme seventh seven",
    8: "huit huitieme 8e 8eme eighth eight",
    9: "neuf neuvieme 9e 9eme ninth nine",
    10: "dix dixieme 10e 10eme tenth ten",
}.items():
    for word in words.split():
        _ORDINALS[word] = number

_LAST = {"dernier", "derniere", "last"}

# Mots autour du numéro, sans importance.
_FILLER = {
    "le", "la", "l", "numero", "num", "no", "n", "number", "the", "option", "choix",
    "choice", "celui", "celle", "ci", "ouvre", "open", "prends", "take", "pick",
    "choisis", "c", "est", "it", "s", "one", "en", "plutot", "alors",
}


def parse_choice(text: str, labels: list[str]) -> int | None:
    """Index (à partir de 0) de l'option désignée, ou None."""
    count = len(labels)
    words = normalize_text(text).split()
    core = [w for w in words if w not in _FILLER] or words
    # « one » est un remplissage (« the second one ») sauf s'il est seul.
    if len(core) == 1:
        word = core[0]
        if word.isdigit():
            number = int(word)
        elif word in _LAST:
            number = count
        else:
            number = _ORDINALS.get(word)
        if number is not None:
            return number - 1 if 1 <= number <= count else None

    # Par le nom : égalité exacte d'abord, puis ressemblance nette et unique.
    wanted = " ".join(words)
    normalized = [normalize_text(label) for label in labels]
    if wanted in normalized:
        return normalized.index(wanted)
    scores = [fuzz.ratio(wanted, label) for label in normalized]
    best = max(scores, default=0)
    if best >= 85 and scores.count(best) == 1:
        return scores.index(best)
    return None
