"""Plugins de Willow.

L'ordre de PLUGIN_CLASSES compte : il départage deux formulations de même
qualité, et c'est l'ordre de recherche de « ouvre X » (appli, site, fichier).
"""

from willow.plugins.assistant import AssistantPlugin
from willow.plugins.base import Plugin

PLUGIN_CLASSES: list[type[Plugin]] = [
    AssistantPlugin,
]


def create_plugins() -> list[Plugin]:
    return [cls() for cls in PLUGIN_CLASSES]
