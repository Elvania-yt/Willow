"""Heures et dates lisibles, en français et en anglais.

Noms des jours et des mois écrits en dur : on ne dépend pas de la langue
réglée dans Windows.
"""

from __future__ import annotations

from datetime import datetime

DAYS = {
    "fr": ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"),
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
}
MONTHS = {
    "fr": ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
           "septembre", "octobre", "novembre", "décembre"),
    "en": ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"),
}


def format_time(moment: datetime, language: str) -> str:
    if language == "fr":
        return f"{moment.hour} h {moment.minute:02d}"
    hour = moment.hour % 12 or 12
    return f"{hour}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"


def format_time_long(moment: datetime, language: str) -> str:
    """« 18 heures 05 », « 1 heure 30 », « 14 heures » : pour répondre à « quelle heure est-il »."""
    if language != "fr":
        return format_time(moment, language)
    unit = "heure" if moment.hour < 2 else "heures"
    minutes = f" {moment.minute:02d}" if moment.minute else ""
    return f"{moment.hour} {unit}{minutes}"


def format_date(moment: datetime, language: str) -> str:
    day = DAYS[language][moment.weekday()]
    month = MONTHS[language][moment.month - 1]
    if language == "fr":
        number = "1er" if moment.day == 1 else str(moment.day)
        return f"{day} {number} {month} {moment.year}"
    return f"{day}, {month} {moment.day}, {moment.year}"


def format_when(moment: datetime, now: datetime, language: str) -> str:
    """« aujourd'hui à 18 h 00 », « demain à 9 h 00 », « mardi 15 décembre à 18 h 00 »."""
    time = format_time(moment, language)
    days = (moment.date() - now.date()).days
    if language == "fr":
        if days == 0:
            return f"aujourd'hui à {time}"
        if days == 1:
            return f"demain à {time}"
        if days == -1:
            return f"hier à {time}"
        date = format_date(moment, language)
        if moment.year == now.year:
            date = date.rsplit(" ", 1)[0]
        return f"{date} à {time}"
    if days == 0:
        return f"today at {time}"
    if days == 1:
        return f"tomorrow at {time}"
    if days == -1:
        return f"yesterday at {time}"
    date = format_date(moment, language)
    if moment.year == now.year:
        date = date.rsplit(",", 1)[0]
    return f"{date} at {time}"
