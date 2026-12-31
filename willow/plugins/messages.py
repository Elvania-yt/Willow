"""Plugin Messages : « envoie j'arrive dans dix minutes à Paul sur Signal ».

Willow demande toujours confirmation, avec le message et le nom, avant d'ouvrir la
messagerie. Ni le message, ni le contact ne vont dans le journal ou l'historique.
"""

from __future__ import annotations

import logging
import re

from rapidfuzz import fuzz

from willow.brain.normalize import normalize_text
from willow.core import contacts as book
from willow.core.contacts import Contact
from willow.plugins.base import (
    IntentSpec,
    Plugin,
    PluginContext,
    Response,
    answer,
    confirm,
    error,
    silent,
)
from willow.services.messenger import APP, Sent, SignalMessenger

log = logging.getLogger("willow.messages")

NAME_SCORE = 85  # nom mal entendu (« Pol ») : la question montre toujours le vrai nom
MAX_NAME_WORDS = 4
OTHER_APPS = frozenset({"whatsapp", "whats app", "discord", "telegram", "messenger", "instagram",
                        "teams", "slack", "sms"})
_APP = re.compile(
    r"\s+(?:sur|dans|via|par|avec|en utilisant|on|in|with|using|through)\s+(\w+(?:\s+app)?)\s*[.!]?$",
    re.IGNORECASE)
_TO = re.compile(r"(?:^|\s)(?:à|a|au|to)\s+", re.IGNORECASE)
_BEFORE_TEXT = re.compile(
    r"^[\s,:]*(?:(?:pour (?:lui )?dire|en disant|disant|saying|that says)\s+)?(?:(?:que|that)\s+)?",
    re.IGNORECASE)


def _split_app(text: str) -> tuple[str, str | None]:
    """« … à Paul sur Signal » → (« … à Paul », « signal »)."""
    match = _APP.search(text)
    app = normalize_text(match.group(1)) if match else ""
    if app == normalize_text(APP) or app in OTHER_APPS:
        return text[:match.start()], app
    return text, None


def _match(name: str, contacts: list[Contact]) -> tuple[float, Contact | None]:
    """(ressemblance, contact), ou (0, None) si aucun nom n'est assez proche."""
    wanted = normalize_text(name)
    scored = sorted(((fuzz.ratio(wanted, normalize_text(c.name)), c) for c in contacts),
                    key=lambda item: -item[0])
    if not scored or scored[0][0] < NAME_SCORE:
        return 0, None
    if len(scored) > 1 and scored[1][0] == scored[0][0]:
        return 0, None  # deux noms aussi proches : on ne choisit pas au hasard
    return scored[0]


def understand(rest: str, contacts: list[Contact]) -> tuple[str, Contact | None, str | None]:
    """(message, contact, messagerie). Le contact est cherché parmi ceux enregistrés :
    « le cadeau est à la maison à Paul » s'adresse à Paul, pas à la maison."""
    rest = rest.strip()
    start = _TO.match(rest)
    if start:  # « à Paul : j'arrive », « à Paul sur Signal que j'arrive »
        words = list(re.finditer(r"\S+", rest[start.end():]))
        # Le nom peut avoir plusieurs mots : on garde la coupure la plus ressemblante.
        ends = [start.end() + word.end() for word in words[:MAX_NAME_WORDS]]
        cuts = [(*_match(rest[start.end():end], contacts), end) for end in ends]
        _, contact, end = max(cuts, key=lambda cut: cut[0], default=(0, None, 0))
        if contact is not None:
            after, app = rest[end:], None
            tail = re.match(r"\s+\S+(?:\s+utilisant)?\s+\w+", after)
            if tail:
                _, app = _split_app(tail.group(0))
                after = after[tail.end():] if app else after
            return after[_BEFORE_TEXT.match(after).end():].strip(), contact, app
    body, app = _split_app(rest)
    for link in reversed(list(_TO.finditer(body))):
        _, contact = _match(body[link.end():], contacts)
        if contact is not None:
            return body[:link.start()].strip(" ,:;«»\""), contact, app
    return body, None, app


class MessagesPlugin(Plugin):
    id = "messages"
    help_key = "help.messages"
    intents = (
        IntentSpec(
            "messages.send",
            ("envoie {rest}", "envoyer {rest}", "envoie un message {rest}",
             "envoie le message {rest}"),
            ("send {rest}", "send a message {rest}", "send the message {rest}"),
            free_text=True,
            private=True,
        ),
    )

    def __init__(self, messenger: SignalMessenger | None = None):
        self._messenger = messenger or SignalMessenger()

    def execute(self, intent: str, params: dict[str, str], ctx: PluginContext) -> Response:
        contacts = book.load(ctx.settings)
        if not contacts:
            return answer(ctx.tr("messages.no_contacts"))
        text, contact, app = understand(params["rest"], contacts)
        if app in OTHER_APPS:
            return error(ctx.tr("messages.only_signal"))
        if contact is None:
            return error(ctx.tr("messages.unknown_contact"))
        if not text:
            return error(ctx.tr("messages.no_text", name=contact.name))
        return confirm(ctx.tr("messages.confirm", text=text, name=contact.name),
                       lambda: self._send(contact, text, ctx))

    def _send(self, contact: Contact, text: str, ctx: PluginContext) -> Response:
        result = self._messenger.send(contact, text, ctx.pause)
        log.info("Envoi d'un message : %s", result.value)
        if result in (Sent.DONE, Sent.STOPPED):
            return silent()
        return error(ctx.tr(f"messages.{result.value}", name=contact.name, title=contact.shown_as))
