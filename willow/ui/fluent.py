"""Import centralisé de PySide6-Fluent-Widgets.

La bibliothèque affiche une publicité sur la sortie standard à l'import : on
la fait taire ici. Le reste de Willow importe qfluentwidgets via ce module.
"""

import contextlib
import io

with contextlib.redirect_stdout(io.StringIO()):
    import qfluentwidgets  # noqa: F401

from qfluentwidgets import (  # noqa: E402
    Action,
    BodyLabel,
    CaptionLabel,
    CheckBox,
    ComboBox,
    FluentIcon,
    FluentWindow,
    IndeterminateProgressBar,
    LineEdit,
    MessageBox,
    PlainTextEdit,
    PrimaryPushButton,
    ProgressBar,
    PushButton,
    ScrollArea,
    SettingCard,
    SettingCardGroup,
    SpinBox,
    StrongBodyLabel,
    SubtitleLabel,
    SwitchButton,
    SystemTrayMenu,
    Theme,
    TransparentToolButton,
    isDarkTheme,
    themeColor,
    setTheme,
)

__all__ = [
    "Action",
    "BodyLabel",
    "CaptionLabel",
    "CheckBox",
    "ComboBox",
    "FluentIcon",
    "FluentWindow",
    "IndeterminateProgressBar",
    "LineEdit",
    "MessageBox",
    "PlainTextEdit",
    "PrimaryPushButton",
    "ProgressBar",
    "PushButton",
    "ScrollArea",
    "SettingCard",
    "SettingCardGroup",
    "SpinBox",
    "StrongBodyLabel",
    "SubtitleLabel",
    "SwitchButton",
    "SystemTrayMenu",
    "Theme",
    "TransparentToolButton",
    "isDarkTheme",
    "themeColor",
    "setTheme",
]
