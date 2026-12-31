# Décisions de Willow

Ce qui a été décidé, pourquoi, et les pièges rencontrés, version par version. **Lire le fichier concerné avant de modifier la partie du code correspondante.**

| Fichier | À lire avant de toucher à |
| --- | --- |
| [v1.md](v1.md) | raccourci global, « ouvre X », apprentissage, focus des fenêtres, tests de l'interface |
| [v1.5-voix.md](v1.5-voix.md) | `willow/voice/` (modèles, micro, transcription, réponses parlées, dialogues), recherche de fichiers, fermeture d'applis |
| [v2-raccourcis.md](v2-raccourcis.md) | alias et routines, `core/shortcuts.py`, page Raccourcis perso |
| [v3-installation.md](v3-installation.md) | `core/install.py`, `core/updates.py`, `tools/`, publication |
| [v3.1-mot-eveil.md](v3.1-mot-eveil.md) | écoute permanente, `voice/wake.py`, `voice/wake_listener.py`, plein écran |
| [messages.md](messages.md) | `plugins/messages.py`, `services/messenger.py`, `core/contacts.py`, page Contacts |
| [v4-compte.md](v4-compte.md) | `core/cloud.py`, `core/sync.py`, `ui/account.py`, page Compte |

## Tenir à jour

- Une nouvelle décision va dans le fichier de sa version, avec sa raison et sa date si elle vient du propriétaire.
- Une décision remplacée n'est pas effacée : la marquer « remplacée » avec un lien vers la nouvelle.
- Ce qui change pour l'utilisateur va dans `CHANGELOG.md`, pas ici.
- `CLAUDE.md` ne reçoit que les règles utiles à toutes les sessions.
