# V2 : alias et routines

**État : terminée (2.0.0).** `tests/test_v2_acceptance.py` crée, modifie, teste et supprime alias et routines par la vraie page des réglages (hors écran), et passe création, usage, liste et suppression à la voix (FR et EN, voix de synthèse).

## Décisions

- Critère de fin : depuis les réglages, on crée, modifie, teste et supprime des alias et des routines, qui marchent à l'écrit et à la voix, en français et en anglais ; tous les tests passent.
- La V2 passe avant le mot d'éveil (1.6).
- Un raccourci perso = un nom, une ou plusieurs phrases déclencheuses, des étapes. Alias = une seule étape ; routine = plusieurs. Chaque étape est une commande Willow écrite normalement (« ouvre Teams », « volume à 30 »), ou une attente de quelques secondes. Rangés dans les réglages synchronisables (`shortcuts.items`).
- Une phrase perso l'emporte sur une commande de Willow ; l'éditeur avertit du conflit. Les étapes ne peuvent pas lancer un autre raccourci (pas de boucle).
- Routine : étapes dans l'ordre, silencieuse si tout va bien ; à la première erreur ou question, elle s'arrête et dit « Étape n sur N ». Les actions à confirmer (éteindre, verrouiller…) sont autorisées et confirmées **une seule fois, avant de commencer**.
- Plan en 7 étapes : 1 enregistrement · 2 reconnaissance · 3 exécution des routines · 4 éditeur dans le panneau · 5 création d'alias par une commande (« quand je dis X, fais Y », alias simples seulement, avec confirmation) · 6 commandes de gestion (« mes raccourcis », suppression avec confirmation, aide) · 7 finitions (recette écrit + voix, 2.0.0).
- Pas de paramètres dans les alias en V2.

## Où est le code

- `core/shortcuts.py` : modèle, vérifications, `ShortcutBook`.
- `Dispatcher.run_shortcut` : exécution.
- `core/shortcut_check.py` : ce que Willow comprend d'une étape, sans rien lancer.
- Panneau : `ui/panel/shortcuts_page.py` + `shortcut_dialog.py`.
- `plugins/shortcuts.py` : « quand je dis X, fais Y », « mes raccourcis », « supprime le raccourci X », aide.

## Détails et pièges

- Une étape ne peut ni créer ni supprimer de raccourci (`SHORTCUT_MANAGEMENT` dans le répartiteur).
- Le plugin reçoit le répartiteur par `Plugin.bind_dispatcher` et importe `core.shortcuts` à l'usage (sinon import circulaire cerveau → plugins).
- La page suit le réglage par un signal Qt : il peut changer depuis le fil des commandes.
- Le texte capté par un `{slot}` perd ses articles de tête (« l'heure stp » → « heure stp ») ; sans gravité, la reconnaissance les ignore.
- Une attente bloque le fil des commandes : une commande tapée pendant ce temps passe après la routine.
- « Quand je dis X, fais Y » : le plugin essaie chaque coupure (ponctuation, puis mots de liaison) et garde celle dont la commande est la mieux comprise, car Whisper met parfois la virgule au mauvais endroit (« music, time. Open Spotify »).
- La phrase d'exemple de Whisper contient « Mes raccourcis » / « My shortcuts ».
- Les choix « lequel supprimer ? » portent le nom seul, pour pouvoir répondre par le nom à la voix.
