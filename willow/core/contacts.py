"""Contacts à qui Willow peut envoyer un message.

Rangés dans le réglage « contacts.items », propre à ce PC : jamais synchronisés.
Ni nom ni numéro dans le journal.
"""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field

from willow.brain.normalize import normalize_text

log = logging.getLogger("willow.contacts")

SETTING = "contacts.items"
MAX_CONTACTS = 200
MAX_NAME = 60
_NUMBER = re.compile(r"\+[1-9]\d{7,14}")


@dataclass(frozen=True)
class Contact:
    name: str  # comme on le dit à Willow
    number: str  # format international : +33612345678
    title: str = ""  # nom affiché par Signal, s'il est différent
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def shown_as(self) -> str:
        return self.title or self.name

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "number": self.number, "title": self.title}

    @classmethod
    def from_dict(cls, data: dict) -> Contact:
        values = [data.get(key, "") for key in ("name", "number", "title")]
        ident = data.get("id") or uuid.uuid4().hex
        if not all(isinstance(value, str) for value in (*values, ident)):
            raise ValueError("contact : texte attendu")
        return cls(values[0].strip(), clean_number(values[1]), values[2].strip(), ident)


def clean_number(text: str) -> str:
    """« +33 6 12-34.56 78 » → « +33612345678 »."""
    return re.sub(r"[\s().\-]", "", text)


def problems(contact: Contact, others: list[Contact]) -> list[str]:
    """Ce qui empêche d'enregistrer ce contact (clés de texte)."""
    found = []
    name = normalize_text(contact.name)
    if not name or len(contact.name) > MAX_NAME or len(contact.title) > MAX_NAME:
        found.append("contacts.error.name")
    if any(normalize_text(o.name) == name for o in others if o.id != contact.id):
        found.append("contacts.error.name_taken")
    if not _NUMBER.fullmatch(contact.number):
        found.append("contacts.error.number")
    return found


def load(settings) -> list[Contact]:
    """Les contacts valides ; un élément abîmé est ignoré sans perdre les autres."""
    kept: list[Contact] = []
    items = settings.get(SETTING)[:MAX_CONTACTS]
    for data in items:
        try:
            contact = Contact.from_dict(data)
        except ValueError:
            continue
        if not problems(contact, kept):
            kept.append(contact)
    if len(kept) < len(items):
        log.warning("%d contact(s) abîmé(s) ignoré(s)", len(items) - len(kept))
    return kept


def save(settings, contacts: list[Contact]) -> None:
    settings.set(SETTING, [c.to_dict() for c in contacts])
    log.info("Contacts enregistrés (%d)", len(contacts))
