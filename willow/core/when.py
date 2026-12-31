"""Lecture du moment d'un rappel, en français et en anglais.

« rappelle-moi d'appeler Léa à 18h » → (« appeler Léa », aujourd'hui 18:00).

Reconnu :
- relatif : « dans 10 minutes », « dans 2 jours », « in an hour » ;
- heure : « à 18h », « 18 h 30 », « à 18 heures 30 », « 18:30 », « at 6pm »,
  « at 6:30 », « à midi », « minuit », « noon », « midnight » ;
- jour : « aujourd'hui », « demain », « après-demain », « lundi », « lundi
  prochain », « today », « tomorrow », « next monday », « on friday » ;
- moment : « ce matin », « cet après-midi », « ce soir », « tonight »,
  « in the morning »… (sans heure : 9 h, 14 h, 20 h ; « 8h du soir » = 20 h).

Une heure déjà passée aujourd'hui, sans jour précisé, veut dire demain.
Le texte de la tâche est rendu tel qu'écrit (majuscules et accents gardés).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from willow.core.durations import UNIT_SECONDS, parse_duration
from willow.core.numbers import _UNITS

WEEKDAYS = {
    "lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4, "samedi": 5,
    "dimanche": 6, "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}
PART_HOURS = {"morning": 9, "afternoon": 14, "evening": 20}
PART_END = {"morning": 12, "afternoon": 18, "evening": 24}
DEFAULT_HOUR = 9  # « demain » sans heure

_DURATION_WORDS = (
    set(UNIT_SECONDS) | set(_UNITS)
    | {"et", "and", "demi", "demie", "half", "quart", "quarts", "quarter", "quarters", "d",
       "heure", "of", "a", "an"}
)
_DANGLING = {"et", "and", "d", "of", "a", "an", "un", "une"}

_PREP = r"(?:\b(?:a|vers|pour|at|around|by|for)\s+)?"
_EN_PREP = ("at", "around", "by", "for")
_CLOCK_FR = re.compile(
    _PREP + r"\b(\d{1,2})\s*(?:h|heures?|:)\s*(\d{2})?(?:\s*(?:min|minutes))?\b"
)
_CLOCK_AMPM = re.compile(_PREP + r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\b\.?")
_CLOCK_BARE_EN = re.compile(r"\b(?:at|around|by)\s+(\d{1,2})\b")
_NAMED = re.compile(_PREP + r"\b(midi|minuit|noon|midnight)\b")
_RELATIVE = re.compile(r"\b(?:dans|in)\s+")
_DAY = re.compile(
    r"\b(apres[- ]demain|the day after tomorrow|day after tomorrow|demain|tomorrow"
    r"|aujourd'hui|aujourd hui|today)\b"
)
_WEEKDAY = re.compile(
    r"\b(?:(ce|on|this|next)\s+)?(" + "|".join(WEEKDAYS) + r")(?:\s+(prochain))?\b"
)
_PART = re.compile(
    r"\b(?:ce|cet|cette|le|du|de l'|in the|this)?\s*"
    r"(matin|morning|apres[- ]midi|afternoon|soir|soiree|evening|tonight)\b"
)
_PART_KIND = {
    "matin": "morning", "morning": "morning",
    "apres-midi": "afternoon", "afternoon": "afternoon",
    "soir": "evening", "soiree": "evening", "evening": "evening", "tonight": "evening",
}
_MONTHS = {
    name: i + 1
    for names in (
        ("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
         "septembre", "octobre", "novembre", "decembre"),
        ("january", "february", "march", "april", "may", "june", "july", "august",
         "september", "october", "november", "december"),
    )
    for i, name in enumerate(names)
}
_MONTH_RE = "|".join(_MONTHS)
_DATE_FR = re.compile(r"\b(?:le\s+)?(\d{1,2}|1er|premier)\s+(" + _MONTH_RE + r")\b")
_DATE_EN = re.compile(
    r"\b(?:on\s+)?(?:the\s+)?(?:(" + _MONTH_RE + r")\s+(\d{1,2})(?:st|nd|rd|th)?"
    r"|(\d{1,2})(?:st|nd|rd|th)?\s+of\s+(" + _MONTH_RE + r"))\b"
)
_TODAY_PARTS = re.compile(r"\b(ce|cet|cette|this)\b|tonight")

_LEADING = re.compile(
    # Mots entiers seulement : « demander » ne commence pas par « de ».
    r"^(?:(?:qu'|d'|me rappeler d'|(?:de|que|to|that|about|of|me rappeler de)\b)\s*)+",
    re.IGNORECASE,
)
_TRAILING = re.compile(
    r"(?:\s*(?:,|\.|;|!|\?|stp|svp|please|s'il te pla[iî]t|s'il vous pla[iî]t))+$",
    re.IGNORECASE,
)


@dataclass
class When:
    due: datetime
    task: str
    past: bool = False  # « aujourd'hui à 8h » alors qu'il est 9h


def _plain(text: str) -> str:
    """Minuscules sans accents, MÊME longueur que le texte (positions communes)."""
    out = []
    for char in text:
        base = unicodedata.normalize("NFD", char)[0]
        out.append("'" if base in "’`´" else base.lower())
    return "".join(out)


class _Text:
    """Texte d'origine + version simplifiée ; on efface ce qui a été lu."""

    def __init__(self, text: str):
        self.original = list(text)
        self.plain = _plain(text)

    def blank(self, start: int, end: int) -> None:
        for i in range(start, end):
            self.original[i] = " "
        self.plain = self.plain[:start] + " " * (end - start) + self.plain[end:]

    def search(self, pattern: re.Pattern):
        match = pattern.search(self.plain)
        if match:
            self.blank(match.start(), match.end())
        return match

    def rest(self) -> str:
        return "".join(self.original)


def _relative(text: _Text) -> int | None:
    """« dans 10 minutes » → secondes (et efface l'expression)."""
    for match in _RELATIVE.finditer(text.plain):
        after = text.plain[match.end():]
        tokens, prev = [], 0
        for token in re.finditer(r"[a-z0-9]+(?:[.,][0-9]+)?", after):
            if after[prev:token.start()].strip(" '-"):
                break  # ponctuation : fin de la durée
            word = token.group()
            if not (word in _DURATION_WORDS or re.fullmatch(r"\d+(?:[.,]\d+)?[a-z]*\d*", word)):
                break
            tokens.append(token)
            prev = token.end()
        while tokens and tokens[-1].group() in _DANGLING:
            tokens.pop()
        if not tokens:
            continue
        end = match.end() + tokens[-1].end()
        seconds = parse_duration(text.plain[match.end():end])
        if seconds:
            text.blank(match.start(), end)
            return seconds
    return None


def _clock(text: _Text) -> tuple[int, int, bool] | None:
    """(heure, minute, ambiguë ?) — ambiguë : « at 6 » peut être 6 h ou 18 h."""
    match = text.search(_CLOCK_AMPM)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2) or 0)
        if not 1 <= hour <= 12 or minute > 59:
            return None
        hour = hour % 12 + (12 if match.group(3) == "p" else 0)
        return hour, minute, False
    match = text.search(_NAMED)
    if match:
        return (12 if match.group(1) in ("midi", "noon") else 0), 0, False
    match = text.search(_CLOCK_FR)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2) or 0)
        if hour > 23 or minute > 59:
            return None
        english = match.group(0).split()[0] in _EN_PREP
        return hour, minute, ":" in match.group(0) and 1 <= hour <= 11 and english
    match = text.search(_CLOCK_BARE_EN)
    if match:
        hour = int(match.group(1))
        if not 0 <= hour <= 23:
            return None
        return hour, 0, 1 <= hour <= 11
    return None


def _date(text: _Text, today: date) -> date | None:
    """« le 25 décembre », « December 25 », « the 3rd of May » (année suivante si passé)."""
    match = text.search(_DATE_FR)
    if match:
        day = 1 if match.group(1) in ("1er", "premier") else int(match.group(1))
        month = _MONTHS[match.group(2)]
    else:
        match = text.search(_DATE_EN)
        if not match:
            return None
        if match.group(1):
            month, day = _MONTHS[match.group(1)], int(match.group(2))
        else:
            day, month = int(match.group(3)), _MONTHS[match.group(4)]
    for year in (today.year, today.year + 1, today.year + 2):
        try:
            target = date(year, month, day)
        except ValueError:
            continue  # 30 février, 29 février hors année bissextile
        if target >= today:
            return target
    return None


def _next_weekday(today: date, weekday: int, strictly_after: bool) -> date:
    days = (weekday - today.weekday()) % 7
    if days == 0 and strictly_after:
        days = 7
    return today + timedelta(days=days)


def _clean_task(rest: str) -> str:
    task = re.sub(r"\s+", " ", rest).strip(" ,;:-")
    task = _TRAILING.sub("", task).strip(" ,;:-")
    task = _LEADING.sub("", task).strip(" ,;:-")
    # « à » ou « at » restés seuls en fin (« appeler Léa à » après « demain »).
    task = re.sub(r"\s+(?:à|a|at|le|on|pour|for)$", "", task, flags=re.IGNORECASE)
    return task.strip(" ,;:-")


def parse_when(text: str, now: datetime) -> When | None:
    """Moment et tâche d'un rappel, ou None si aucun moment n'est donné."""
    t = _Text(text)
    now = now.replace(microsecond=0)

    seconds = _relative(t)
    if seconds:
        return When(now + timedelta(seconds=seconds), _clean_task(t.rest()))

    date_target = _date(t, now.date())
    day_match = None if date_target else t.search(_DAY)
    weekday_match = None if (date_target or day_match) else t.search(_WEEKDAY)
    part_match = t.search(_PART)  # avant l'heure : « après-midi » contient « midi »
    clock = _clock(t)
    if not (date_target or day_match or weekday_match or clock or part_match):
        return None

    part = _PART_KIND[part_match.group(1).replace(" ", "-")] if part_match else None
    part_today = bool(part_match and _TODAY_PARTS.search(part_match.group(0)))

    explicit_day = True
    if date_target:
        target = date_target
    elif day_match:
        word = day_match.group(1)
        offset = 2 if ("apres" in word or "after" in word) else (
            1 if word in ("demain", "tomorrow") else 0)
        target = now.date() + timedelta(days=offset)
    elif weekday_match:
        strictly = bool(weekday_match.group(1) == "next" or weekday_match.group(3))
        target = _next_weekday(now.date(), WEEKDAYS[weekday_match.group(2)], strictly)
    else:
        target = now.date()
        explicit_day = part_today

    if clock:
        hour, minute, ambiguous = clock
        if part in ("afternoon", "evening") and 1 <= hour <= 11:
            hour += 12
            ambiguous = False
        elif part == "morning" and hour == 12:
            hour = 0
    else:
        hour, minute, ambiguous = PART_HOURS.get(part, DEFAULT_HOUR), 0, False

    due = datetime.combine(target, datetime.min.time()).replace(hour=hour, minute=minute)
    if ambiguous and not explicit_day and due <= now:
        later = due + timedelta(hours=12)
        if later > now:
            due = later
    past = False
    if (due <= now and not clock and part and due.date() == now.date()
            and now.hour < PART_END[part] - 1):
        # « cet après-midi » dit à 14 h 30 : on garde l'après-midi, une heure plus tard.
        due = now.replace(second=0) + timedelta(hours=1)
    if due <= now:
        if weekday_match and due.date() == now.date():
            due += timedelta(days=7)  # « lundi à 8h » un lundi à 9h : lundi prochain
        elif explicit_day:
            past = True
        else:
            due += timedelta(days=1)
    return When(due, _clean_task(t.rest()), past)
