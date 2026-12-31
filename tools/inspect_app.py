"""Diagnostic : ce qu'une appli ouverte montre à l'API d'accessibilité de Windows.

    .venv\\Scripts\\python.exe tools\\inspect_app.py "Minecraft Launcher" [--wait 20]

Sert à savoir si Willow peut agir dans une appli (« clique sur Jouer dans… »).
Il ne clique sur rien et n'écrit rien. Il compte les contrôles par type ; pour les
boutons et les champs, il n'affiche un nom que si c'est un mot courant de la liste
KNOWN. Tout autre nom (contact, message, document…) est remplacé par sa longueur :
le résultat peut être partagé.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from willow.brain.normalize import normalize_text  # noqa: E402
from willow.services import ui_automation, window_control  # noqa: E402

KNOWN = {normalize_text(word) for word in (
    "Jouer", "Play", "Lancer", "Launch", "Installer", "Install", "Mettre à jour", "Update",
    "Se connecter", "Log in", "Sign in", "Connexion", "Réduire", "Minimize", "Agrandir",
    "Maximize", "Fermer", "Close", "Envoyer", "Send", "Envoyer un message", "Send message",
    "Rechercher", "Search", "Message", "Taper un message", "Type a message", "Écrire un message",
    "Nouvelle discussion", "New chat", "Réglages", "Settings", "Paramètres", "Annuler", "Cancel",
)}
MAX_LINES = 60


def safe_name(name: str) -> str:
    if not name:
        return "(sans nom)"
    return f"« {name} »" if normalize_text(name) in KNOWN else f"(nom masqué, {len(name)} caractères)"


def report(found) -> list[str]:
    counts = Counter(c.kind for c in found)
    lines = ["Types : " + (", ".join(f"{k} {n}" for k, n in counts.most_common()) or "aucun")]
    details = Counter()
    for control in found:
        if control.kind not in ("button", "splitbutton", "edit", "document"):
            continue
        able = ["activable"] if control.invokable else []
        able += ["écriture"] if control.writable else []
        details[f"  {control.kind:<9} {safe_name(control.name)}"
                f"{'' if control.enabled else ' [grisé]'} {' '.join(able)}".rstrip()] += 1
    shown = [line + (f"  (x{n})" if n > 1 else "") for line, n in details.items()]
    return lines + shown[:MAX_LINES] + (["  …"] if len(shown) > MAX_LINES else [])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("app", help="nom de l'appli, déjà ouverte")
    parser.add_argument("--wait", type=float, default=10,
                        help="secondes laissées à l'appli pour montrer son contenu")
    args = parser.parse_args(argv)
    wanted = normalize_text(args.app)
    deadline = time.monotonic() + args.wait
    latest: dict[int, list] = {}
    while True:
        for window in window_control.list_windows():
            if any(normalize_text(label) == wanted for label in window.labels):
                try:
                    found = ui_automation.controls(window.handle)
                except OSError as exc:
                    print(exc)
                    continue
                latest[window.handle] = found
        if time.monotonic() > deadline:
            break
        time.sleep(1)
    if not latest:
        print("Aucune fenêtre ouverte à ce nom.")
        return 1
    for number, found in enumerate(latest.values(), 1):
        print(f"Fenêtre {number}")
        print("\n".join(report(found)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
