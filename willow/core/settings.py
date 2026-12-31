"""Réglages de Willow.

Tous les réglages sont déclarés dans SCHEMA, avec leur valeur par défaut,
leurs valeurs permises et une marque « synchronisable ». Les réglages
synchronisables partiront avec le compte en V4 ; les autres sont propres à la
machine (chemins, raccourci clavier…). Ajouter un réglage = ajouter une ligne
dans SCHEMA.

Le fichier settings.json a deux sections, « synced » et « local ». Il est
écrit de façon atomique (fichier temporaire puis remplacement). Un fichier
illisible est mis de côté (settings.corrupt-<date>.json) et Willow repart des
valeurs par défaut au lieu de planter. Une valeur invalide est remplacée par
sa valeur par défaut, avec un avertissement dans le journal.
"""

from __future__ import annotations

import copy
import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("willow.settings")

FILE_FORMAT_VERSION = 1


@dataclass(frozen=True)
class Setting:
    """Déclaration d'un réglage."""

    key: str
    default: Any
    synced: bool
    choices: tuple | None = None
    minimum: int | None = None
    maximum: int | None = None
    # Liste d'objets (raccourcis perso) : seule la forme générale est vérifiée
    # ici ; chaque élément est vérifié par son propre module, qui ignore les
    # éléments abîmés sans perdre les autres.
    items_are_objects: bool = False

    def is_valid(self, value: Any) -> bool:
        # type() strict : True ne doit pas passer pour un entier, ni l'inverse.
        if type(value) is not type(self.default):
            return False
        if self.choices is not None and value not in self.choices:
            return False
        if self.minimum is not None and value < self.minimum:
            return False
        if self.maximum is not None and value > self.maximum:
            return False
        if isinstance(value, list) and not self.items_are_objects:
            if not all(isinstance(v, str) for v in value):
                return False
        return True


SCHEMA: tuple[Setting, ...] = (
    # Général
    Setting("general.language", "auto", synced=True, choices=("auto", "fr", "en")),
    Setting(
        "general.autostart",
        "delayed",
        synced=False,
        choices=("delayed", "immediate", "never"),
    ),
    Setting("general.autostart_delay", 30, synced=False, minimum=0, maximum=600),
    Setting("general.hotkey", "ctrl+alt+space", synced=False),
    Setting("general.first_run_done", False, synced=False),
    # Personnalité
    Setting(
        "personality.tone", "sober", synced=True, choices=("sober", "butler", "casual")
    ),
    # Intelligence (seul le niveau basique existe en V1)
    Setting("intelligence.level", "basic", synced=True, choices=("basic",)),
    # Fichiers : les chemins sont propres à chaque machine
    Setting("files.forbidden_folders", [], synced=False),
    # Confidentialité
    Setting("privacy.history_enabled", True, synced=True),
    # Voix (V1.5). Le micro choisi est propre à la machine.
    Setting("voice.mode", "hotkey", synced=True, choices=("hotkey", "text")),
    Setting("voice.microphone", "", synced=False),
    # Écoute permanente (« Willow, … ») : jamais synchronisée, pour qu'un PC n'ouvre
    # jamais le micro d'un autre.
    Setting("voice.wake", False, synced=False),
    # Dépend du micro et de la pièce : propre à la machine.
    Setting("voice.wake_sensitivity", "medium", synced=False,
            choices=("low", "medium", "high")),
    Setting("voice.pause_fullscreen", True, synced=True),
    # Signal de réveil, cumulable.
    Setting("voice.wake_animation", True, synced=True),
    Setting("voice.wake_sound", False, synced=True),
    Setting("voice.wake_reply", False, synced=True),
    Setting("voice.speak", True, synced=True),
    Setting("voice.sounds", True, synced=True),
    Setting("voice.fr_voice", "fr_FR-siwis-medium", synced=True,
            choices=("fr_FR-siwis-medium", "fr_FR-tom-medium")),
    Setting("voice.speed", 100, synced=True, minimum=50, maximum=200),
    # Raccourcis perso (V2) : alias et routines, voir core/shortcuts.py.
    Setting("shortcuts.items", [], synced=True, items_are_objects=True),
    # Contacts des messages : des noms et des numéros, jamais envoyés en ligne.
    Setting("contacts.items", [], synced=False, items_are_objects=True),
    # Mises à jour (V3) : seul accès réseau automatique de Willow.
    Setting("updates.check", True, synced=False),
    Setting("updates.last_check", 0, synced=False, minimum=0),
)

_BY_KEY: dict[str, Setting] = {s.key: s for s in SCHEMA}


class Settings:
    """Réglages chargés en mémoire, sauvegardés à chaque modification."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._values: dict[str, Any] = {
            s.key: copy.deepcopy(s.default) for s in SCHEMA
        }
        self._listeners: list[Callable[[str, Any], None]] = []

    def subscribe(self, listener: Callable[[str, Any], None]) -> None:
        """listener(clé, valeur) est appelé après chaque changement sauvegardé."""
        self._listeners.append(listener)

    def _notify(self, key: str, value: Any) -> None:
        for listener in list(self._listeners):
            try:
                listener(key, copy.deepcopy(value))
            except Exception:
                # Un écouteur qui plante ne doit ni bloquer les autres ni
                # empêcher la sauvegarde, déjà faite.
                log.exception("Erreur en appliquant le réglage %s", key)

    # --- Chargement et sauvegarde -------------------------------------------

    @classmethod
    def load(cls, path: Path) -> Settings:
        """Charge les réglages ; ne lève jamais d'exception pour un fichier abîmé."""
        settings = cls(path)
        if not settings.path.exists():
            log.info("Aucun fichier de réglages : valeurs par défaut")
            settings.save()
            return settings

        try:
            # utf-8-sig : accepte un fichier réenregistré avec BOM (Bloc-notes, PowerShell).
            raw = json.loads(settings.path.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, dict):
                raise ValueError("la racine du fichier n'est pas un objet JSON")
        except (OSError, ValueError) as exc:  # JSONDecodeError hérite de ValueError
            settings._quarantine(exc)
            settings.save()
            return settings

        changed = settings._merge(raw)
        if changed:
            settings.save()
        return settings

    def _merge(self, raw: dict) -> bool:
        """Reprend les valeurs valides du fichier. Renvoie True s'il faut réécrire."""
        changed = raw.get("version") != FILE_FORMAT_VERSION
        present: set[str] = set()
        for section in ("synced", "local"):
            values = raw.get(section, {})
            if not isinstance(values, dict):
                log.warning("Section « %s » invalide, ignorée", section)
                changed = True
                continue
            present.update(values)
            for key, value in values.items():
                setting = _BY_KEY.get(key)
                if setting is None:
                    log.warning("Réglage inconnu ignoré : %s", key)
                    changed = True
                elif not setting.is_valid(value):
                    log.warning(
                        "Valeur invalide pour %s (%r) : valeur par défaut", key,
                        # Raccourcis, contacts : contenu personnel, jamais dans le journal.
                        "…" if setting.items_are_objects else value,
                    )
                    changed = True
                else:
                    self._values[key] = value
        # Un réglage absent du fichier (nouvelle version de Willow) y est ajouté.
        if set(_BY_KEY) - present:
            changed = True
        return changed

    def _quarantine(self, error: Exception) -> None:
        """Met de côté un fichier illisible pour repartir des valeurs par défaut."""
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"settings.corrupt-{stamp}.json")
        try:
            os.replace(self.path, backup)
            log.error(
                "Réglages illisibles (%s) : fichier mis de côté sous %s, "
                "valeurs par défaut utilisées",
                error,
                backup.name,
            )
        except OSError:
            log.exception("Réglages illisibles et impossibles à mettre de côté")

    def save(self) -> None:
        """Écrit le fichier de façon atomique."""
        data = {
            "version": FILE_FORMAT_VERSION,
            "synced": {s.key: self._values[s.key] for s in SCHEMA if s.synced},
            "local": {s.key: self._values[s.key] for s in SCHEMA if not s.synced},
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(tmp, self.path)

    # --- Lecture et écriture ------------------------------------------------

    def get(self, key: str) -> Any:
        """Valeur d'un réglage (copie : la modifier ne change pas les réglages)."""
        if key not in _BY_KEY:
            raise KeyError(f"Réglage inconnu : {key}")
        return copy.deepcopy(self._values[key])

    def set(self, key: str, value: Any) -> None:
        """Change un réglage et sauvegarde aussitôt."""
        setting = _BY_KEY.get(key)
        if setting is None:
            raise KeyError(f"Réglage inconnu : {key}")
        if not setting.is_valid(value):
            raise ValueError(f"Valeur invalide pour {key} : {value!r}")
        if self._values[key] == value:
            return
        self._values[key] = copy.deepcopy(value)
        self.save()
        self._notify(key, value)

    def reset(self, key: str) -> None:
        """Remet un réglage à sa valeur par défaut."""
        setting = _BY_KEY.get(key)
        if setting is None:
            raise KeyError(f"Réglage inconnu : {key}")
        self.set(key, copy.deepcopy(setting.default))

    def synced_values(self) -> dict[str, Any]:
        """Réglages à envoyer au compte (V4)."""
        return {s.key: copy.deepcopy(self._values[s.key]) for s in SCHEMA if s.synced}
