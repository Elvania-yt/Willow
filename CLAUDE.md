# CLAUDE.md

Ce fichier guide Claude Code sur le projet Willow. Il ne contient que les règles utiles à chaque session.

- Spec complète : `docs/cahier-des-charges.md`. En cas de doute, elle fait foi, sauf écart noté dans les décisions.
- Décisions et pièges, version par version : `docs/decisions/` (tableau plus bas).
- Ce qui a changé à chaque version : `CHANGELOG.md`.

## Le projet

Willow est un assistant pour Windows 10/11 (style Jarvis) qui ouvre des applis, trouve des fichiers et pilote le PC, par écrit (V1) puis à la voix (V1.5). Il est destiné à son créateur et à quelques proches, chacun sur son PC. Textes de l'interface en français et en anglais.

**État : 3.1.0 publiée (24/12/2026).** V1, V1.5, V2, V3 et mot d'éveil terminés. **En cours : V4 (compte et synchronisation)**, étapes 1 à 4 écrites, projet Supabase à créer par le propriétaire. Pas encore d'IA ni de MCP (V5) : seulement leurs points d'accroche (interface du cerveau).

## Principes (non négociables)

- **Local d'abord** : tout marche hors ligne. Aucun envoi réseau, sauf la vérification des mises à jour, le téléchargement des modèles de voix (avec accord) et le compte, si l'utilisateur s'en sert (V4).
- **Discret** : rien ne s'affiche quand une action réussit. Les questions (heure, date…) ont toujours une réponse. Les erreurs et commandes non comprises sont toujours signalées, avec une suggestion si possible.
- **Prudent** : éteindre, redémarrer et verrouiller le PC demandent une confirmation (bouton à l'écrit). « Laisse tomber » / « never mind » annule la commande en cours.
- **Dossiers interdits** : exclus de toutes les recherches, jamais écrits dans l'historique ni dans les journaux.
- **Robuste** : un plugin qui plante ne fait jamais tomber Willow. L'erreur est attrapée, journalisée, et un message clair s'affiche.
- **Tout est réglable** dans le panneau de contrôle, construit au fur et à mesure des réglages.
- **Extensible** : une action = un plugin indépendant.

## Stack

Python 3.11+ (la machine de dev a 3.14). Environnement virtuel dans `.venv`.

| Besoin | Outil |
| --- | --- |
| Interface (barre de texte, panneau, Mica, thème clair/sombre) | PySide6 + PySide6-Fluent-Widgets |
| Icône de la barre des tâches | `QSystemTrayIcon` |
| Raccourci global | API Windows `RegisterHotKey` |
| Tolérance aux fautes | RapidFuzz |
| Applis | raccourcis `.lnk` du menu Démarrer + `shell:AppsFolder` |
| Fichiers | index Windows Search (ADO/OLE DB), repli sur un parcours limité |
| Volume, médias | pycaw + touches multimédia virtuelles |
| Luminosité | screen-brightness-control |
| Réglages / historique | JSON / SQLite dans `%APPDATA%\Willow` |

Validés aussi : `pywin32` (lien .lnk, Windows Search, applis du Store, DPAPI), `pytest` (dev uniquement), et pour la voix `onnx-asr`, `onnxruntime`, `piper-tts`, `sounddevice`, `numpy`.

**Demander avant d'ajouter toute autre dépendance**, et vérifier ses DLL sur ce PC : le Contrôle intelligent des applications (Smart App Control) bloque celles qui ne sont pas signées, et doit rester actif.

## Architecture

Toute commande devient du texte → le **cerveau** la traduit en intention + paramètres → le **plugin** concerné l'exécute → une **réponse** (texte, ou rien si succès) revient à l'interface.

- Le cerveau est derrière une interface commune (`texte → intention + paramètres + confiance`). Le niveau basique (mots-clés + RapidFuzz) pourra être remplacé par une IA locale ou en ligne **sans toucher aux plugins**.
- Le cerveau ne fait jamais d'action lui-même, et les plugins n'analysent jamais le texte brut.
- Règle d'ambiguïté : une commande d'extinction sans objet explicite (« ordinateur », « PC », « computer ») vise Willow, pas le PC.

## Plugins

- Un plugin = un fichier dans `willow/plugins/`.
- Chaque plugin déclare : ses intentions, leurs formulations FR et EN, leurs paramètres, une fonction d'exécution, et `confirmation requise` oui/non.
- L'exécution passe toujours par le gestionnaire de plugins, qui attrape les exceptions et gère la confirmation. Un plugin n'affiche jamais de fenêtre lui-même : il renvoie une réponse.
- Les plugins ne touchent pas à l'interface Qt directement.
- Liste et ordre des plugins : `willow/plugins/__init__.py` (`PLUGIN_CLASSES`). L'ordre départage les égalités et fixe l'ordre de « ouvre X » : appli → site → fichier. Un plugin qui sait ouvrir quelque chose implémente `resolve_open()`.
- Les mots du dialogue (oui, non, laisse tomber) sont déclarés dans `assistant.py` mais traités par `core/dispatcher.py`, qui retient la question en cours. Elle expire à la fermeture de la barre et au bout de 2 minutes.
- Cerveau : sur un texte court (moins de 5 lettres), il n'accepte que des mots exacts. Ainsi « ou » ne devient jamais « oui ». Ne pas assouplir.
- `tests/test_phrases.py` vérifie que **chaque formulation déclarée** donne sa propre intention. Ajouter au tableau `PHRASES` les variantes FR/EN de chaque nouveau plugin.
- Les tests bloquent `os.startfile`, `webbrowser` et les programmes autres que Python (`tests/conftest.py`) : un test ne doit jamais lancer quoi que ce soit sur le PC. Injecter un faux lanceur dans le plugin. Ils remplacent aussi la vraie recherche Windows Search (`file_search.search_index`) par une recherche vide, coupent le bip et le thread des rappels : injecter un faux index (`FileSearch(index=…)`).
- Notifications hors barre (minuteur, rappel) : `ctx.notify(texte)`, utilisable depuis n'importe quel thread. Un plugin qui lance un thread l'arrête dans `stop()`.
- Apprentissage : `ctx.record_use(kind, clé)` quand une chose est ouverte, `ctx.usage_boost()` pour départager (jusqu'à +3, seulement au-dessus de 60). Les choix dans une liste et les « Tu voulais dire… ? » acceptés sont retenus via `open.remembered()`. Ces appels ne lèvent jamais d'erreur et ne font rien si l'historique est désactivé.
- Fichiers : tout chemin passe par `ctx.is_forbidden()` avant d'être proposé, ouvert ou noté. **Ne jamais journaliser un chemin ou un nom de fichier, ni le texte d'un rappel.** Le filtre `forbidden.RedactingFilter` n'est qu'un filet de sécurité.

## Textes et langues

- Tous les textes affichés passent par les fichiers de traduction `willow/i18n/fr.json` et `en.json`, déclinés selon la personnalité (sobre / majordome / décontracté). Aucune chaîne d'interface en dur dans le code.
- Les commandes sont acceptées en français **et** en anglais, quelle que soit la langue de l'interface.

## Données et sécurité

- Les données de Willow vivent dans `%APPDATA%\Willow` (réglages `settings.json`, base SQLite `willow.db` pour rappels, historique et apprentissage, journaux dans `logs\`). **Ne jamais écrire dans les dossiers de l'utilisateur** (seule exception : le raccourci du bureau, si la case est cochée à l'installation).
- Les réglages synchronisables (panneau, alias, personnalité, voix, langue) sont regroupés dans un même module, séparés des réglages propres à la machine (dossiers interdits, historique), pour préparer la V4.
- Chaque erreur est journalisée avec la version de Willow.

## Commandes

- Python du projet : `.venv\Scripts\python.exe` (venv créé depuis Python 3.14).
- Lancer : `.venv\Scripts\python.exe -m willow`, ou double-clic sur `Willow.pyw` (sans console ; se relance avec le Python du venv). Tests : `.venv\Scripts\python.exe -m pytest`.
- Démarrage avec Windows : valeur « Willow » dans `HKCU\...\CurrentVersion\Run` (`core/autostart.py`), qui lance `Willow.pyw --autostart`. Une instance avec `WILLOW_DATA_DIR` (essais) ne touche jamais au registre.
- Modèles de la voix : `python -m willow.voice.models [download|status]`, ou le bouton du panneau (section Voix).
- Git n'est pas dans le PATH de toutes les sessions : `%LOCALAPPDATA%\Programs\Git\cmd\git.exe`.
- Paquet, zip et publication : `tools\build.py`, `tools\verify_bundle.py`, `tools\release.py`, `tools\publish.py` (voir `docs/decisions/v3-installation.md`).

## Interdits et pièges

**Avec le PC du propriétaire**

- **Jamais de frappes simulées (SendKeys…) ni de captures d'écran** : il peut être en jeu. Tester l'interface hors écran (`QT_QPA_PLATFORM=offscreen` + `QTest`), et lui donner une procédure pour les vérifications visuelles.
- **Jamais écouter son micro.** Les tests n'utilisent ni micro ni haut-parleurs ; il fait lui-même les essais au micro.
- Avant de lancer toute la suite de tests, regarder si le propriétaire joue : limiter alors les cœurs et le nombre de groupes. Un PC saturé fait aussi échouer des tests à la voix.
- **Toujours son accord explicite avant de créer un dépôt, de pousser ou de publier.**

**Sécurité**

- Le son n'est jamais écrit sur disque ni dans les journaux.
- Une confirmation à la voix exige un « oui » net, mot pour mot. Au moindre doute, Willow redemande et n'agit pas.
- Fermer une appli : `WM_CLOSE` seulement, jamais d'arrêt forcé.
- Supabase : adresse et clé **publique** seulement, jamais de clé secrète dans le dépôt ni les outils. Ni jeton ni adresse e-mail dans les journaux.

**Code**

- Noms en anglais, commentaires et docs en français.
- Importer qfluentwidgets via `willow.ui.fluent`.
- `triggered` des `Action` / `QAction` transmet un booléen : brancher via `lambda *_: ...`.
- Signaux d'objets qui survivent à la fenêtre (téléchargeur) : méthodes de QObject, jamais de lambdas.
- Ne jamais nommer un attribut comme une méthode de Qt (`done`, `close`…).
- Communication entre instances : tester avec un vrai second processus, pas un thread.
- Tests en parallèle : garder dans un même processus les fichiers qui réservent `ctrl+alt+shift+…` (raccourci global partagé).

## Décisions

**Lire le fichier concerné avant de modifier la partie correspondante.**

| Avant de toucher à | Lire |
| --- | --- |
| Raccourci global, « ouvre X », apprentissage, focus des fenêtres | `docs/decisions/v1.md` |
| Voix (`willow/voice/`), recherche de fichiers, fermeture d'applis | `docs/decisions/v1.5-voix.md` |
| Alias et routines | `docs/decisions/v2-raccourcis.md` |
| Installation, mises à jour, paquet, publication (`tools/`) | `docs/decisions/v3-installation.md` |
| Mot d'éveil, écoute permanente, plein écran | `docs/decisions/v3.1-mot-eveil.md` |
| Messages (Signal) et contacts | `docs/decisions/messages.md` |
| Compte et synchronisation | `docs/decisions/v4-compte.md` |

## Méthode de travail

- Version par version, et dans chaque version étape par étape. On vérifie que l'étape marche avant de passer à la suite.
- **Un commit git à la fin de chaque étape.**
- Tests : chaque formulation FR et EN du tableau des commandes doit donner la bonne intention (`tests/`).
- Ne pas écrire de code d'une étape tant que le plan n'est pas validé par le propriétaire.
- Nouvelle décision ou nouveau piège : dans le fichier de sa version (`docs/decisions/`), pas ici, sauf si la règle sert à toutes les sessions.
- Changement visible par l'utilisateur : une ligne dans `CHANGELOG.md`, sous « Non publié ». À la publication, cette partie prend le numéro et la date de la version, et sert de base à `docs/notes-<version>.md`.
