"""Lire et actionner la fenêtre d'une autre appli, par l'API d'accessibilité de
Windows (UI Automation), celle des lecteurs d'écran.

Aucune frappe ni clic de souris simulés : Willow demande au bouton lui-même de
s'activer. S'il ne le trouve pas, il le sait et n'agit pas.

Ce qui est lu ici (noms de boutons, de conversations…) appartient à
l'utilisateur : jamais dans le journal.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from _ctypes import COMError

# Types de contrôles (UIA_*ControlTypeId).
KINDS = {
    50000: "button", 50002: "checkbox", 50003: "combobox", 50004: "edit", 50005: "link",
    50006: "image", 50007: "listitem", 50008: "list", 50011: "menuitem", 50019: "tab",
    50020: "text", 50024: "treeitem", 50025: "custom", 50026: "group", 50029: "dataitem",
    50030: "document", 50031: "splitbutton", 50032: "window", 50033: "pane", 50034: "header",
}
_IDS = {name: number for number, name in KINDS.items()}
_CONTROL_TYPE, _NAME, _ENABLED = 30003, 30005, 30010
_CAN_INVOKE, _CAN_WRITE, _CLASS = 30031, 30043, 30012
_INVOKE, _VALUE = 10000, 10002
_DESCENDANTS = 4
CLICKABLE = ("button", "splitbutton", "link", "menuitem")


@dataclass(frozen=True)
class Control:
    kind: str
    name: str
    enabled: bool = True
    invokable: bool = False  # un bouton que Willow peut activer
    writable: bool = False  # un champ où Willow peut écrire
    class_name: str = ""  # classe HTML dans une appli web (Electron)
    element: Any = None  # objet COM, valable dans le thread qui l'a lu


def _automation():
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()  # sans effet si déjà fait dans ce thread
    # Définitions de l'API gardées en mémoire : rien n'est écrit dans le dossier de Willow.
    comtypes.client.gen_dir = None
    module = comtypes.client.GetModule("UIAutomationCore.dll")
    return module, comtypes.client.CreateObject(module.CUIAutomation,
                                                interface=module.IUIAutomation)


def controls(handle: int, *kinds: str) -> list[Control]:
    """Contrôles de ces types dans la fenêtre (tous si aucun type). OSError si
    la fenêtre est fermée ou refuse la lecture."""
    try:
        _, uia = _automation()
        condition = uia.CreateTrueCondition()
        if kinds:
            condition = uia.CreatePropertyCondition(_CONTROL_TYPE, _IDS[kinds[0]])
            for kind in kinds[1:]:
                condition = uia.CreateOrCondition(
                    condition, uia.CreatePropertyCondition(_CONTROL_TYPE, _IDS[kind]))
        cache = uia.CreateCacheRequest()
        for prop in (_CONTROL_TYPE, _NAME, _ENABLED, _CAN_INVOKE, _CAN_WRITE,
                     _CLASS):
            cache.AddProperty(prop)
        found = uia.ElementFromHandle(handle).FindAllBuildCache(_DESCENDANTS, condition, cache)
        elements = [found.GetElement(i) for i in range(found.Length)]
        return [Control(KINDS.get(e.CachedControlType, "other"), e.CachedName or "",
                        bool(e.CachedIsEnabled), bool(e.GetCachedPropertyValue(_CAN_INVOKE)),
                        bool(e.GetCachedPropertyValue(_CAN_WRITE)), e.CachedClassName or "", e)
                for e in elements]
    except (COMError, ValueError) as exc:  # fenêtre fermée, appli en administrateur…
        raise OSError(f"fenêtre illisible ({type(exc).__name__})") from None


def invoke(control: Control) -> None:
    """Active un bouton, comme un lecteur d'écran. OSError s'il a disparu."""
    try:
        module, _ = _automation()
        pattern = control.element.GetCurrentPattern(_INVOKE)
        pattern.QueryInterface(module.IUIAutomationInvokePattern).Invoke()
    except (COMError, ValueError) as exc:
        raise OSError(f"bouton inactivable ({type(exc).__name__})") from None


def texts(control: Control) -> list[str]:
    """Textes affichés à l'intérieur d'un contrôle, dans l'ordre."""
    try:
        _, uia = _automation()
        condition = uia.CreatePropertyCondition(_CONTROL_TYPE, _IDS["text"])
        found = control.element.FindAll(_DESCENDANTS, condition)
        return [found.GetElement(i).CurrentName or "" for i in range(found.Length)]
    except (COMError, ValueError) as exc:
        raise OSError(f"texte illisible ({type(exc).__name__})") from None


def _value_pattern(control: Control):
    module, _ = _automation()
    pattern = control.element.GetCurrentPattern(_VALUE)
    return pattern.QueryInterface(module.IUIAutomationValuePattern)


def read(control: Control) -> str:
    """Contenu d'un champ."""
    try:
        return _value_pattern(control).CurrentValue or ""
    except (COMError, ValueError) as exc:
        raise OSError(f"champ illisible ({type(exc).__name__})") from None


def write(control: Control, text: str) -> None:
    """Remplace le contenu d'un champ. L'appelant relit toujours le résultat."""
    try:
        control.element.SetFocus()
        _value_pattern(control).SetValue(text)
    except (COMError, ValueError) as exc:
        raise OSError(f"champ non modifiable ({type(exc).__name__})") from None


# Fonctions que les tests doivent remplacer (voir tests/conftest.py).
REAL_ACTIONS = ("controls", "invoke", "texts", "read", "write")
