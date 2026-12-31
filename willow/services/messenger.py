"""Envoyer un message dans Signal, par l'API d'accessibilité de Windows.

Rien ne part tant que tout n'est pas vérifié : la conversation ouverte est celle du
contact, le champ était vide, le texte relu est exactement celui demandé, et la
conversation n'a pas changé entre-temps. Au moindre doute, Willow n'envoie pas.

Repères relevés dans le code de Signal Desktop 8.39 : classes HTML pour le titre et
le champ (indépendantes de la langue), nom du bouton d'envoi en français et en anglais.
"""

from __future__ import annotations

import os
import time
from enum import Enum
from typing import Callable

from willow.core.contacts import Contact
from willow.services import ui_automation, window_control
from willow.services.app_control import POLL
from willow.services.app_index import app_text

APP = "Signal"
OPEN_TIMEOUT = 45  # secondes : démarrage de Signal compris
STEP_TIMEOUT = 8
HEADER_CLASS = "module-ConversationHeader__header--clickable"
FIELD_CLASS = "ql-editor"
SEND_NAMES = {app_text(name) for name in ("Envoyer un message", "Send Message")}


class Sent(Enum):
    DONE = "done"
    STOPPED = "stopped"
    NOT_INSTALLED = "not_installed"
    WRONG_CHAT = "wrong_chat"  # la conversation du contact n'est pas apparue
    DRAFT = "draft"  # un brouillon attend déjà dans le champ
    NOT_WRITTEN = "not_written"
    NO_SEND = "no_send"
    UNSURE = "unsure"  # bouton activé, mais le champ n'est pas vide : à vérifier


class SignalMessenger:
    def __init__(self, windows=window_control, ui=ui_automation,
                 opener: Callable[[str], None] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self._windows = windows
        self._ui = ui
        self._open = opener or (lambda link: os.startfile(link))
        self._clock = clock

    def send(self, contact: Contact, text: str, pause: Callable[[float], bool]) -> Sent:
        """pause(secondes) : attend, et renvoie True si l'utilisateur a tout annulé."""
        try:
            self._open(f"sgnl://signal.me/#p/{contact.number}")
        except OSError:
            return Sent.NOT_INSTALLED
        found = self._wait(lambda: self._field(contact), OPEN_TIMEOUT, pause)
        if not found:
            return Sent.STOPPED if found is None else Sent.WRONG_CHAT
        try:
            if self._ui.read(found).strip():
                return Sent.DRAFT
            self._ui.write(found, text)
            ready = self._wait(lambda: self._ready(contact, text), STEP_TIMEOUT, pause)
            if not ready:
                written = self._field(contact)
                result = Sent.NO_SEND if written and self._same(written, text) else Sent.NOT_WRITTEN
                if written:
                    self._ui.write(written, "")  # le champ était vide : on le rend vide
                return Sent.STOPPED if ready is None else result
        except OSError:
            return Sent.NOT_WRITTEN  # fenêtre fermée en route
        try:
            self._ui.invoke(ready)
        except OSError:
            return Sent.UNSURE
        empty = self._wait(lambda: self._emptied(contact), STEP_TIMEOUT, lambda s: pause(s) and False)
        return Sent.DONE if empty else Sent.UNSURE

    # --- Lecture de la fenêtre ----------------------------------------------------

    def _controls(self) -> list:
        window = next((w for w in self._windows.list_windows()
                       if any(app_text(label) == app_text(APP) for label in w.labels)), None)
        return self._ui.controls(window.handle) if window else []

    def _chat(self, contact: Contact) -> list:
        """Les contrôles de la fenêtre si la conversation ouverte est celle du contact."""
        controls = self._controls()
        headers = [c for c in controls if HEADER_CLASS in c.class_name]
        if len(headers) != 1:
            return []
        # Le premier texte du titre est le nom entier : « Paul » n'est pas « Paul Martin ».
        texts = self._ui.texts(headers[0])
        return controls if texts and app_text(texts[0]) == app_text(contact.shown_as) else []

    def _field(self, contact: Contact):
        fields = [c for c in self._chat(contact) if FIELD_CLASS in c.class_name and c.writable]
        return fields[0] if len(fields) == 1 else False

    def _same(self, field, text: str) -> bool:
        return " ".join(self._ui.read(field).split()) == " ".join(text.split())

    def _ready(self, contact: Contact, text: str):
        """Le bouton d'envoi, si la conversation et le texte sont toujours les bons."""
        controls = self._chat(contact)
        fields = [c for c in controls if FIELD_CLASS in c.class_name and c.writable]
        buttons = [c for c in controls if c.kind == "button" and c.invokable and c.enabled
                   and app_text(c.name) in SEND_NAMES]
        if len(fields) != 1 or len(buttons) != 1 or not self._same(fields[0], text):
            return False
        return buttons[0]

    def _emptied(self, contact: Contact) -> bool:
        field = self._field(contact)
        return bool(field) and not self._ui.read(field).strip()

    def _wait(self, look: Callable, timeout: float, pause: Callable[[float], bool]):
        """Ce que look() finit par trouver, False au bout du délai, None si annulé."""
        deadline = self._clock() + timeout
        while True:
            try:
                found = look()
            except OSError:
                found = False  # fenêtre en train de changer : on y revient
            if found or self._clock() >= deadline:
                return found
            if pause(POLL):
                return None
