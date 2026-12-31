"""Plugins de Willow.

L'ordre de PLUGIN_CLASSES compte : il départage deux formulations de même
qualité, et c'est l'ordre de recherche de « ouvre X » (appli, site, fichier).
"""

from willow.plugins.apps import AppsPlugin
from willow.plugins.assistant import AssistantPlugin
from willow.plugins.base import Plugin
from willow.plugins.close import ClosePlugin
from willow.plugins.control import ControlPlugin
from willow.plugins.files import FilesPlugin
from willow.plugins.games import GamesPlugin
from willow.plugins.info import InfoPlugin
from willow.plugins.media import MediaPlugin
from willow.plugins.messages import MessagesPlugin
from willow.plugins.open import OpenPlugin
from willow.plugins.reminders import RemindersPlugin
from willow.plugins.shortcuts import ShortcutsPlugin
from willow.plugins.system import SystemPlugin
from willow.plugins.web import WebPlugin

PLUGIN_CLASSES: list[type[Plugin]] = [
    AssistantPlugin,
    OpenPlugin,
    AppsPlugin,  # « ouvre X » : à égalité, une appli passe avant…
    GamesPlugin,  # … un jeu dont le launcher demande un clic
    WebPlugin,  # … un site
    FilesPlugin,  # … un fichier
    MediaPlugin,
    SystemPlugin,
    ClosePlugin,
    ControlPlugin,
    InfoPlugin,
    RemindersPlugin,
    MessagesPlugin,
    ShortcutsPlugin,
]


def create_plugins() -> list[Plugin]:
    return [cls() for cls in PLUGIN_CLASSES]
