"""Import centralisé de PySide6-Fluent-Widgets.

La bibliothèque affiche une publicité sur la sortie standard à l'import : on
la fait taire ici. Le reste de Willow importe qfluentwidgets via ce module.
"""

import contextlib
import io

with contextlib.redirect_stdout(io.StringIO()):
    import qfluentwidgets  # noqa: F401

from qfluentwidgets import Action, SystemTrayMenu, Theme, setTheme  # noqa: E402

__all__ = ["Action", "SystemTrayMenu", "Theme", "setTheme"]
