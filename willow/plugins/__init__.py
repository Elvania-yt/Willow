"""Plugins de Willow.

L'ordre de PLUGIN_CLASSES compte : il départage deux formulations de même
qualité, et c'est l'ordre de recherche de « ouvre X » (appli, site, fichier).
"""

from willow.plugins.apps import AppsPlugin
from willow.plugins.assistant import AssistantPlugin
from willow.plugins.base import Plugin
from willow.plugins.open import OpenPlugin

PLUGIN_CLASSES: list[type[Plugin]] = [
    AssistantPlugin,
    OpenPlugin,
    AppsPlugin,  # « ouvre X » cherche d'abord une appli…
]


def create_plugins() -> list[Plugin]:
    return [cls() for cls in PLUGIN_CLASSES]
