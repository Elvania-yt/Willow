"""Emplacements des données de Willow.

Toutes les données vivent dans %APPDATA%\\Willow. Willow n'écrit jamais
dans les dossiers de l'utilisateur.

La variable d'environnement WILLOW_DATA_DIR remplace ce dossier : elle sert
aux tests et aux essais sans toucher aux vraies données.
"""

import os
from pathlib import Path

APP_NAME = "Willow"
ENV_OVERRIDE = "WILLOW_DATA_DIR"


def data_dir() -> Path:
    """Dossier racine des données, créé s'il n'existe pas."""
    override = os.environ.get(ENV_OVERRIDE)
    if override:
        base = Path(override)
    else:
        appdata = os.environ.get("APPDATA")
        if not appdata:
            raise RuntimeError("La variable d'environnement APPDATA est introuvable.")
        base = Path(appdata) / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def logs_dir() -> Path:
    """Dossier des journaux d'erreurs, créé s'il n'existe pas."""
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_path() -> Path:
    """Fichier des réglages (JSON)."""
    return data_dir() / "settings.json"


def database_path() -> Path:
    """Base SQLite : rappels, historique, apprentissage."""
    return data_dir() / "willow.db"
