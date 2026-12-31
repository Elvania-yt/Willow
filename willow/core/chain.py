"""Plusieurs commandes en une phrase : « ouvre Steam puis Spotify ».

La phrase n'est coupée que si chaque morceau est compris : un nom, un rappel ou
une recherche peut contenir « puis ». Le verbe peut n'être dit qu'une fois
(« ouvre Steam puis Spotify »), seulement pour ouvrir ou fermer.
"""

from __future__ import annotations

import re
from typing import Callable

from willow.brain.base import ParseResult

_LINK = re.compile(r"[\s,;]+(?:(?:et|and)\s+)?(?:puis|ensuite|then)[\s,]+", re.IGNORECASE)
# Le texte de ces commandes va jusqu'au bout de la phrase, « puis » compris.
FREE_TEXT = frozenset({"reminders.add", "web.search", "web.youtube",
                       "messages.send"})
# « ouvre X puis Y » : Y reprend le verbe de X.
SAME_VERB = frozenset({"open.any", "apps.open", "web.open", "files.open", "close.app"})


def split(text: str, parse: Callable[[str], ParseResult | None]) -> list[str] | None:
    """Les commandes de la phrase, dans l'ordre, ou None si elle n'en contient qu'une.

    parse : ce que Willow comprend d'un morceau, None s'il ne peut pas être une étape."""
    links = list(_LINK.finditer(text))
    if not links:
        return None
    starts = [0] + [link.end() for link in links]
    ends = [link.start() for link in links] + [len(text)]
    commands: list[str] = []
    previous: ParseResult | None = None
    for start, end in zip(starts, ends):
        part = text[start:end].strip()
        result = parse(part) if part else None
        if result is None and part and previous is not None and previous.intent in SAME_VERB:
            part = f"{previous.matched.split()[0]} {part}"
            result = parse(part)
            if result is not None and result.intent not in SAME_VERB:
                result = None
        if result is None:
            return None
        if result.intent in FREE_TEXT:
            commands.append(text[start:].strip())
            break
        commands.append(part)
        previous = result
    return commands if len(commands) > 1 else None
