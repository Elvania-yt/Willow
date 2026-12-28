# CLAUDE.md

Ce fichier guide Claude Code sur le projet Willow. La spec complète est dans `docs/cahier-des-charges.md` : en cas de doute, elle fait foi.

## Le projet

Willow est un assistant pour Windows 10/11 (style Jarvis) qui ouvre des applis, trouve des fichiers et pilote le PC, par écrit (V1) puis à la voix (V1.5). Il est destiné à son créateur et à quelques proches, chacun sur son PC. Textes de l'interface en français et en anglais.

**Fait : V1, V1.5, V2, V3, et le mot d'éveil « Willow » (3.1.0, prévu comme 1.6),** sans modèle à entraîner : abandonné le 23/12/2026, repris le 24/12/2026 (décisions du propriétaire). Prochaine version : la V4 (compte et synchronisation), étapes 2 à 4 écrites, étape 1 (projet Supabase) à faire par le propriétaire. Pas encore de compte, de synchronisation (V4), d'IA ni de MCP (V5) : seulement leurs points d'accroche (interface du cerveau, module de réglages synchronisables).

## Principes (non négociables)

- **Local d'abord** : tout marche hors ligne. Aucun envoi réseau en V1 à V3, sauf la vérification des mises à jour.
- **Discret** : rien ne s'affiche quand une action réussit. Les questions (heure, date…) ont toujours une réponse. Les erreurs et commandes non comprises sont toujours signalées, avec une suggestion si possible.
- **Prudent** : éteindre, redémarrer et verrouiller le PC demandent une confirmation (bouton à l'écrit). « Laisse tomber » / « never mind » annule la commande en cours.
- **Dossiers interdits** : exclus de toutes les recherches, jamais écrits dans l'historique ni dans les journaux.
- **Robuste** : un plugin qui plante ne fait jamais tomber Willow. L'erreur est attrapée, journalisée, et un message clair s'affiche.
- **Tout est réglable** dans le panneau de contrôle, construit au fur et à mesure des réglages.
- **Extensible** : une action = un plugin indépendant.

## Stack (V1)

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

**Demander avant d'ajouter toute dépendance absente de ce tableau.**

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

- Les données de Willow vivent dans `%APPDATA%\Willow` (réglages `settings.json`, base SQLite `willow.db` pour rappels, historique et apprentissage, journaux dans `logs\`). **Ne jamais écrire dans les dossiers de l'utilisateur.**
- Les réglages synchronisables (panneau, alias, personnalité, voix, langue) sont regroupés dans un même module, séparés des réglages propres à la machine (dossiers interdits, historique), pour préparer la V4.
- Chaque erreur est journalisée avec la version de Willow.

## Commandes

- Python du projet : `.venv\Scripts\python.exe` (venv créé depuis Python 3.14).
- Lancer : `.venv\Scripts\python.exe -m willow`, ou double-clic sur `Willow.pyw` (sans console ; se relance avec le Python du venv). Tests : `.venv\Scripts\python.exe -m pytest`.
- Démarrage avec Windows : valeur « Willow » dans `HKCU\...\CurrentVersion\Run` (`core/autostart.py`), qui lance `Willow.pyw --autostart`. Une instance avec `WILLOW_DATA_DIR` (essais) ne touche jamais au registre.
- État : **V1 terminée (1.0.0)**. `tests/test_v1_acceptance.py` passe chaque exemple V1 du cahier des charges par Willow entier. **V1.5 terminée (1.5.0), sans le mot d'éveil** : `tests/test_v15_acceptance.py` passe chaque commande V1 à la voix (FR et EN, voix de synthèse) par le raccourci. Les étapes 8 (entraînement du mot d'éveil) et 9 (écoute permanente + pause en plein écran) sont reportées à une version suivante (1.6) : le Contrôle intelligent des applications bloque PyTorch (`torch._C`), donc l'entraînement openWakeWord prévu sur la RTX 5060 est impossible (décision du propriétaire, 19/12/2026). Pistes : entraîneur maison sans PyTorch (numpy + onnxruntime + Piper, sur le processeur) ou carnet Colab officiel lancé par le propriétaire.
- Modèles de la voix : `python -m willow.voice.models [download|status]`, ou le bouton du panneau (section Voix).
- Git n'est pas dans le PATH de toutes les sessions : `%LOCALAPPDATA%\Programs\Git\cmd\git.exe`.
- Dépendances validées hors tableau : `pywin32` (lien .lnk, Windows Search, applis du Store) et `pytest` (dev uniquement).

## Décisions validées (V1)

- Code (noms) en anglais, commentaires et docs en français.
- Raccourci global via `RegisterHotKey` (pas la bibliothèque `keyboard`). Défaut `Ctrl+Alt+Espace`, choisi dans un mini-assistant au premier lancement (langue, raccourci, dossiers interdits).
- « Ouvre X » : appli sûre, puis site connu, puis fichier. « ouvre le fichier / le site X » force le choix.
- Apprentissage V1 : les applis et fichiers souvent ouverts remontent en tête, et les corrections acceptées (« tu voulais dire… ? » → oui) sont retenues.
- « Signaler un problème » : `mailto:` prérempli (version, description) + ouverture du dossier des journaux, car `mailto:` ne joint pas de fichier. Adresse de destination à fournir par le propriétaire.
- La vérification des mises à jour arrive en V3, avec l'installeur.
- Critère de fin de la V3 (validé le 22/12/2026) : un proche installe Willow en une ligne, le met à jour depuis les réglages et le désinstalle, sans droits administrateur et sans blocage de Windows ; tous les tests passent.
- Critère de fin de la V1 : toutes les commandes V1 du tableau marchent à l'écrit et tous les tests passent.
- Toujours importer qfluentwidgets via `willow.ui.fluent` (qui fait taire la publicité affichée à l'import).
- Les `Action` / `QAction` transmettent un booléen à `triggered` : brancher via `lambda *_: ...`, sinon le signal ou la méthode cible plante.
- Tester une communication entre instances avec un vrai second processus, pas un thread (QLocalSocket ne marche pas depuis un thread Python dans le même processus).
- **Jamais de frappes simulées (SendKeys…) ni de captures d'écran sur le PC du propriétaire** pour tester l'interface : il peut être en jeu. Tester hors écran (`QT_QPA_PLATFORM=offscreen` + `QTest`), et donner au propriétaire une procédure pour les vérifications visuelles.
- Focus Windows : une fenêtre ne prend le premier plan que si le processus en a le droit (raccourci `WM_HOTKEY`, clic sur l'icône, ou `AllowSetForegroundWindow` cédé par la seconde instance).
- PySide6-Fluent-Widgets tire le PySide6 complet (WebEngine inclus) : à alléger au moment du paquet PyInstaller (V3).

## Décisions validées (V1.5 : la voix)

- Critère de fin : toutes les commandes V1 marchent à la voix, en français et en anglais, par le raccourci et par « Willow », sur le PC du propriétaire ; tous les tests passent. **Appliqué en 1.5.0 au raccourci seulement** (« par Willow » reporté avec le mot d'éveil).
- Tout le code vocal dans `willow/voice/`. La voix n'est qu'une entrée (micro → texte) et une sortie (réponse → parole) : cerveau, répartiteur et plugins ne changent pas.
- Plan en 11 étapes : 1 modèles · 2 micro + section Écoute · 3 transcription · 4 raccourci pour parler · 5 réponses parlées · 6 dialogues à la voix · 7 signal de réveil · 8 entraînement du mot d'éveil · 9 écoute permanente + pause en plein écran · 10 assistant et panneau · 11 finitions (recette vocale, 1.5.0).
- Modèles (~440 Mo : Whisper **small** int8 en ONNX, détecteur de parole Silero, voix Piper siwis et tom (FR) et lessac (EN), plus le mot d'éveil à venir), révisions et empreintes figées dans `voice/models.py` : **un seul téléchargement, avec l'accord de l'utilisateur**, depuis Hugging Face, dans `%APPDATA%\Willow\models`. Aucun autre accès réseau. L'installeur V3 pourra les inclure.
- Transcription sur le **processeur par défaut** (la carte graphique reste aux jeux, et les PC des proches n'ont pas forcément de NVIDIA) ; GPU en option plus tard.
- **Un seul raccourci** : `Ctrl+Alt+Espace` ouvre la barre et écoute ; taper une lettre arrête l'écoute.
- Dépendances validées : `onnx-asr` (remplace `faster-whisper`), `onnxruntime`, `openwakeword`, `piper-tts`, `sounddevice`, `numpy`.
- **Contrôle intelligent des applications (Smart App Control) est actif sur le PC du propriétaire et doit le rester.** Il bloque les DLL non signées de `ctranslate2` et `av` : faster-whisper est impossible. Whisper tourne donc via `onnx-asr` sur `onnxruntime` (signé Microsoft). Vérifier toute nouvelle dépendance à DLL sur ce PC avant de l'adopter. En V3, un exe Willow non signé risque d'être bloqué de la même façon chez les proches (prévoir la signature).
- Reconnaissance guidée (`voice/stt.py`) : une phrase d'exemple (« Willow, ouvre Spotify. Lance Word. Trouve mon CV… Oui. Non. ») est donnée à Whisper avant chaque écoute, et la langue est limitée au français et à l'anglais. Cela passe par l'intérieur d'`onnx-asr` 0.13 (repli sur l'API publique s'il change). Revers : sur un quasi-silence, Whisper peut sortir un mot de l'exemple (« Oui ») ; le détecteur de parole et un seuil de volume l'empêchent, et l'étape 6 doit garder la confirmation vocale stricte.
- `clean_transcript` corrige les erreurs fréquentes (« Willow » entendu « Ouilot », « Oui, l'eau »… ; « Mets » entendu « Mais » devant un article) et jette les phrases inventées par Whisper (« Sous-titres réalisés par… »).
- Raccourci : barre fermée → s'ouvre et écoute ; barre ouverte sans écoute → réécoute (pour répondre à une question) ; pendant l'écoute → ferme. Sans modèles ou en mode « Texte seulement », c'est la barre de texte de la V1.
- Dialogues à la voix (`voice/dialog.py`) : après une question dite, Willow réécoute tout seul la réponse. « Oui » n'est accepté que mot pour mot parmi les formules de `assistant.yes` (jamais par ressemblance) ; une autre commande bien comprise remplace la question ; sinon il redemande, deux fois au plus, puis abandonne sans rien faire. Toute question affichée (même tapée) suit cette règle si on y répond à la voix.
- Assistant du premier lancement : section voix (mode, micro et son test, téléchargement des modèles). `ui/voice_tools.py` : un seul `ModelDownloader` par application, partagé par l'assistant et le panneau (un téléchargement continue après l'assistant) ; `MicLevelTest` pour les tests du micro. Brancher les signaux d'objets qui survivent (téléchargeur) sur des méthodes de QObject, jamais sur des lambdas.
- Sons d'écoute (`voice/earcons.py`, réglage `voice.sounds`) : fabriqués en mémoire, joués sur un flux à part (jamais `sd.play`, que la parole utilise). Les blocs du micro pendant le son de départ sont ignorés.
- Les voix de synthèse des tests sont sans bruit aléatoire (`noise_scale=0`) : sinon Piper change le son à chaque lancement et les tests de transcription deviennent aléatoires.
- Hors écoute permanente (3.1) : micro ouvert seulement pendant une écoute, fermé en pause, quand on tape, quand la barre se ferme et quand Willow parle.
- Tests : `tests/conftest.py` interdit les flux `sounddevice`, la voix SAPI et le réseau. Les tests qui demandent les vrais modèles (`tests/voice_helpers.py`) les lisent dans `%APPDATA%\Willow\models` et sont sautés s'ils manquent ; les phrases « dites » sont fabriquées par Piper en mémoire.
- (Remplacé, voir « Décisions validées (3.1 : mot d'éveil) ».) Mot d'éveil « Willow » : modèle openWakeWord personnalisé, entraîné sur le PC du propriétaire (RTX 5060) dans un environnement séparé, supprimé ensuite. **Ne lancer l'entraînement que lorsque le propriétaire confirme qu'il ne joue pas.**
- Vie privée et sécurité : le son n'est jamais écrit sur disque ni dans les journaux. Claude n'écoute jamais le micro du propriétaire ; les tests n'utilisent ni micro ni haut-parleurs (voix de synthèse fabriquées en mémoire). Les essais au micro sont faits par le propriétaire.
- Willow ne parle que si on lui a parlé, et coupe le micro pendant qu'il parle. Une confirmation vocale exige un « oui » net ; au moindre doute il redemande et n'agit pas.

## Corrections après la V1.5 (22/12/2026)

- **Micro faible** : le K66 du propriétaire était à 13 % dans Windows ; la transcription jetait les phrases sous `MIN_RMS` sans le dire. `audio.boost_quiet` amplifie la phrase, seulement après le détecteur de parole (contrôleur) ; `MIN_RMS` reste contre le silence. Un « oui » amplifié ne confirme jamais (`last_was_boosted`) : Willow redemande de plus près, car Whisper peut inventer « Oui » (mot de sa phrase d'exemple) dans un souffle amplifié.
- **Windows Search** : lire `System.ItemUrl`, jamais `System.ItemPathDisplay` (chemin traduit, « Utilisateurs » : fichier impossible à ouvrir et dossiers interdits contournés).
- **Fermer** (demande du propriétaire, absent du cahier des charges) : `plugins/close.py` + `services/window_control.py`. `WM_CLOSE` seulement, jamais d'arrêt forcé ; ni titre ni chemin dans le journal ; les mots désignant l'ordinateur en sont exclus.
- Cerveau : à égalité, le petit mot devant un paramètre départage (« monte le son **à** 80 » règle, « **de** 20 » ajoute).
- Les jeux dont le raccourci `.url` n'est que sur le bureau (Epic…) sont dans l'index des applis.
- Pas gérés : veille, extinction différée, fermer la session.

## Décisions validées (V2 : alias et routines)

- Critère de fin : depuis les réglages, on crée, modifie, teste et supprime des alias et des routines, qui marchent à l'écrit et à la voix, en français et en anglais ; tous les tests passent.
- La V2 passe avant le mot d'éveil (1.6).
- Un raccourci perso = un nom, une ou plusieurs phrases déclencheuses, des étapes. Alias = une seule étape ; routine = plusieurs. Chaque étape est une commande Willow écrite normalement (« ouvre Teams », « volume à 30 »), ou une attente de quelques secondes. Rangés dans les réglages synchronisables (`shortcuts.items`).
- Une phrase perso l'emporte sur une commande de Willow ; l'éditeur avertit du conflit. Les étapes ne peuvent pas lancer un autre raccourci (pas de boucle).
- Routine : étapes dans l'ordre, silencieuse si tout va bien ; à la première erreur ou question, elle s'arrête et dit « Étape n sur N ». Les actions à confirmer (éteindre, verrouiller…) sont autorisées et confirmées **une seule fois, avant de commencer**.
- Plan en 7 étapes : 1 enregistrement · 2 reconnaissance · 3 exécution des routines · 4 éditeur dans le panneau · 5 création d'alias par une commande (« quand je dis X, fais Y », alias simples seulement, avec confirmation) · 6 commandes de gestion (« mes raccourcis », suppression avec confirmation, aide) · 7 finitions (recette écrit + voix, 2.0.0).
- Pas de paramètres dans les alias en V2.
- État : **V2 terminée (2.0.0)**. `tests/test_v2_acceptance.py` crée, modifie, teste et supprime alias et routines par la vraie page des réglages (hors écran), et passe création, usage, liste et suppression à la voix (FR et EN, voix de synthèse). Détails (`core/shortcuts.py` : modèle, vérifications, `ShortcutBook` ; `Dispatcher.run_shortcut` ; `core/shortcut_check.py` : ce que Willow comprend d'une étape, sans rien lancer ; panneau `ui/panel/shortcuts_page.py` + `shortcut_dialog.py` ; plugin `plugins/shortcuts.py` : « quand je dis X, fais Y », « mes raccourcis », « supprime le raccourci X », aide ; une étape ne peut ni créer ni supprimer de raccourci, `SHORTCUT_MANAGEMENT` dans le répartiteur). Le plugin reçoit le répartiteur par `Plugin.bind_dispatcher` et importe `core.shortcuts` à l'usage (sinon import circulaire cerveau → plugins). La page suit le réglage par un signal Qt (il peut changer depuis le fil des commandes). Le texte capté par un `{slot}` perd ses articles de tête (« l'heure stp » → « heure stp ») ; sans gravité, la reconnaissance les ignore. Une attente bloque le fil des commandes (une commande tapée pendant ce temps passe après la routine). Quand je dis X, fais Y : le plugin essaie chaque coupure (ponctuation, puis mots de liaison) et garde celle dont la commande est la mieux comprise, car Whisper met parfois la virgule au mauvais endroit (« music, time. Open Spotify »). La phrase d'exemple de Whisper contient « Mes raccourcis » / « My shortcuts ». Les choix « lequel supprimer ? » portent le nom seul, pour pouvoir répondre par le nom à la voix.

## Décisions validées (V3 : installation et mises à jour)

- **Pas de PyInstaller ni d'Inno Setup** (écart au cahier des charges, décidé par le propriétaire le 21/12/2026) : le Contrôle intelligent des applications bloque tout exe non signé (y compris le `.tmp` d'Inno Setup), et la signature Azure n'est pas ouverte aux particuliers en France. Willow tourne sur le **Python embarqué officiel** (`pythonw.exe` signé par la PSF), version et empreinte figées dans `tools/build.py`.
- Paquet : dossier `python/` (Python embarqué, `Lib/site-packages` avec les dépendances copiées depuis `.venv`, PySide6 allégé) + `app/willow/`. Lancement : `python\pythonw.exe -m willow`.
- Installation par Willow lui-même (`--install`), sans droits administrateur : `%LOCALAPPDATA%\Programs\Willow\versions\<version>`, jonction `current`, raccourci du menu Démarrer, entrée « Applications installées » (HKCU), désinstallation par `--uninstall`.
- Distribution : zip sur GitHub Releases (dépôt **public**), installation en une ligne PowerShell (pas de marque « vient d'Internet »), guide « Débloquer le zip » en secours.
- Mises à jour : une seule requête à GitHub au démarrage (désactivable), téléchargement après accord, empreinte vérifiée, installation à côté de l'ancienne version, retour arrière si échec.
- Les modèles de voix restent téléchargés au premier lancement.
- « Signaler un problème » écrit à l'adresse du créateur (`REPORT_EMAIL`).
- **Raccourci sur le bureau** (étape 7, décision du propriétaire) : case « Créer un raccourci sur le bureau » de la fenêtre d'installation, **décochée par défaut**, absente des mises à jour. Seule exception à « ne jamais écrire dans les dossiers de l'utilisateur ». Son chemin est noté dans `desktop-shortcut.txt` (dossier d'installation) : la désinstallation retire ce fichier-là, et aucun autre. Bureau trouvé par `SHGetFolderPath` (suit OneDrive).
- Réglages → Aide → **Guide d'utilisation** : ouvre le README du dépôt dans le navigateur (`guide_url`). Les tests interdisent `QDesktopServices.openUrl`.
- Plan en 7 étapes : 1 paquet · 2 installation · 3 distribution (zip + PowerShell) · 4 mises à jour · 5 publication sur GitHub · 6 guide et recette (installation et mise à jour réelles par le propriétaire) · 7 finitions (3.0.0).
- État : **V3 terminée (3.0.2, 23/12/2026).** 2.9.0 et 2.9.1 publiées sur Elvania-yt/Willow (la 2.9.0 a des bugs corrigés en 2.9.1, et son `install.ps1` attend la fermeture de Willow). Recette du 22/12/2026 par le propriétaire : installation réelle de la 2.9.0 en une ligne PowerShell, puis mise à jour réelle vers la 2.9.1 par Réglages → Aide (jonction `current`, registre, menu Démarrer et réglages vérifiés). Étape 7 (finitions, 3.0.0) : raccourci du bureau en option, bouton Guide, README et guide à jour ; recette finale par le propriétaire (mise à jour 2.9.1 → 3.0.0, désinstallation réelle en gardant les données, réinstallation en une ligne). Recette du 23/12/2026 : mise à jour 2.9.1 → 3.0.0 réussie, mais deux bugs corrigés en **3.0.1** : la fenêtre d'installation démarrait seule et grisait la case du bureau (elle attend maintenant le bouton **Installer** ; une mise à jour démarre seule), et le dossier d'installation n'était jamais effacé (`subprocess` échappait les guillemets en `\"`, que cmd ne lit pas : `delete_later_command` passe une ligne toute faite, `cmd /d /s /c`, et l'effacement est lancé à la fermeture de la fenêtre, `UninstallWindow.clean_up`). « Supprimer aussi mes données » demande un second clic avec avertissement (le propriétaire avait coché la case par erreur et perdu ses données). Recette de la 3.0.1 : installation avec la case du bureau réussie, mais Fermer et la croix de la fenêtre de désinstallation plantaient (attribut `self.done` qui cachait `QDialog.done`) : corrigé en **3.0.2** (`uninstalled`, `clean_up` dans un `finally`). **Ne jamais nommer un attribut comme une méthode de Qt** (`test_windows_never_hide_qt_methods`). Recette finale de la 3.0.2 par le propriétaire (23/12/2026) : mise à jour 3.0.1 → 3.0.2 par Réglages → Aide, désinstallation réelle en gardant les données (dossier d'installation entièrement effacé, restes des anciennes versions compris), réinstallation en une ligne avec le raccourci du bureau ; données, modèles et réglages retrouvés, aucune erreur au journal. `install.ps1` n'utilise jamais `Start-Process -Wait` (il attendrait la fermeture de Willow). Tests en parallèle : garder dans un même processus les fichiers qui réservent `ctrl+alt+shift+…` (raccourci global partagé). Outils : `tools\build.py` construit `build\Willow-<version>` (≈ 314 Mo : PySide6 « Essentials » seul et allégé, sans Addons ni WebEngine), vérifie l’empreinte et la signature PSF de `python.exe`/`pythonw.exe`. `tools\verify_bundle.py` lance toute la suite de tests avec le Python du paquet (copie + pytest + QtTest). Version de Python embarquée = celle de `.venv` (empreinte à ajouter dans `EMBED_SHA256` à chaque changement). Installation : `core/install.py` (`Layout`, `System` remplaçable, `install`, `switch_to`, `uninstall`), fenêtres `ui/installer.py`, entrée `python -m willow --install [--no-launch]` / `--uninstall`. Un Willow ouvert est prié de se fermer par le canal local (message `quit`). Icône `.ico` fabriquée à l'installation (`icons.ico_bytes`). `conftest.py` interdit les vraies actions de `System` (raccourci, registre, lancement, effacement) dans les tests. **Limite des 260 caractères** : aucun chemin du paquet ne dépasse 120 caractères (vérifié par `build.py`, outils d'onnxruntime et dossiers de tests retirés). Distribution : `tools/release.py` (zip avec `Installer Willow.cmd`, `.sha256`, `install.ps1` en ASCII qui contient l'adresse du zip et son empreinte ; `WILLOW_ZIP` et `WILLOW_INSTALL_DRYRUN` pour l'essayer sans réseau ni installation), guide `docs/installation.md` (adresse du dépôt à compléter à l'étape 5). `GITHUB_REPO` dans `willow/__init__.py`, vide tant que le dépôt n'existe pas. Le paquet se reconnaît par `install.bundle_dir()` (4 niveaux au-dessus de `core/install.py`). Mises à jour (étape 4) : `core/updates.py` (une requête `releases/latest`, rejet des brouillons/préversions et des adresses hors github.com, téléchargement vérifié par empreinte, `unpack` dans `versions/<v>` avec contrôle du dossier racine, des chemins et du manifeste), `ui/updater.py` (`UpdateService` : vérification 60 s après le démarrage, au plus une fois par 24 h, réglage `updates.check` ; rien ne se télécharge sans clic), carte dans la page Aide. L'installation lance la nouvelle version avec `--install --update` ; si elle ne démarre pas (`started_fine`), `roll_back` remet l'ancienne. `conftest.py` interdit aussi `updates._open` et `updates.fetch_text`. Publication (étape 5) : `tools/publish.py` (API REST GitHub en Python pur, `gh` n'est pas installé ; jeton dans `GITHUB_TOKEN`, jamais affiché). Il vérifie dist\ (empreinte, `install.ps1`, `GITHUB_REPO` du zip = dépôt), git propre, commit déjà poussé, dépôt public, version absente, demande « oui », crée un brouillon, envoie les fichiers, puis rend la version publique (brouillon supprimé en cas d'échec). **Toujours l'accord explicite du propriétaire avant de créer le dépôt, de pousser ou de publier.**

## Décisions validées (3.1 : mot d'éveil)

- Pas d'openWakeWord ni d'entraînement, aucune dépendance ni modèle en plus : le détecteur de parole attend une phrase, Whisper la transcrit, et elle n'est gardée que si elle commence par « Willow ».
- Version **3.1.0** : une « 1.6 » ne serait jamais proposée aux Willow en 3.0.2.
- Plan en 6 étapes : 1 reconnaissance de « Willow » · 2 écoute permanente · 3 pause en plein écran · 4 réglages (activation, sensibilité, signal de réveil) · 5 essai avec la voix du propriétaire · 6 finitions (recette, guide, 3.1.0).
- État : **3.1 terminée et publiée (3.1.0, 24/12/2026).** Essai au vrai micro par le propriétaire le 24/12/2026 (version de développement, environ 5 minutes) : 10 appels au journal, tous compris, plein écran vérifié, aucun ajustement demandé. Un essai plus long, pour les réactions pour rien, reste à faire. `tests/test_v31_acceptance.py` passe les commandes V1 après « Willow » (FR et EN, voix de synthèse) et une conversation qui ne déclenche rien.
- Limite connue : « Willow, éteins l'ordinateur » peut être entendu « Willow est un ordinateur ». Ne pas le corriger : une phrase ordinaire ne doit jamais proposer d'éteindre le PC.
- Réglage `voice.wake` : faux par défaut, **jamais synchronisé** (un PC n'ouvre pas le micro d'un autre).
- Mode d'écoute du panneau et de l'assistant : raccourci / toujours à l'écoute / texte seulement. Il est rangé dans deux réglages, `voice.mode` (synchronisé) et `voice.wake` : toujours passer par `listen_mode()` et `set_listen_mode()` (`voice/wake.py`).
- Plein écran (`services/fullscreen.py`, `voice.pause_fullscreen`, oui par défaut) : regardé toutes les 2 s, et seulement en écoute permanente. Seule la fenêtre au premier plan compte ; ni titre ni nom d'appli lus. Le raccourci marche toujours. `conftest.py` remplace `is_fullscreen`.
- Sensibilité (`voice.wake_sensitivity`, propre au PC), liste à 3 niveaux au lieu du curseur du cahier des charges : basse = nom net seulement ; moyenne = erreurs de transcription connues aussi ; haute = tout premier mot ressemblant. Un nom pas net exige toujours une commande derrière.
- Signal de réveil cumulable : `voice.wake_animation` (contour de la barre, seul actif par défaut), `voice.wake_sound` (indépendant de `voice.sounds`), `voice.wake_reply` (« Oui ? », après « Willow » seul, sauf si la commande a déjà commencé).
- `voice/wake.py` (`WakeMatcher`) : « Willow » seul, ou « Willow » suivi d'une commande **vraiment comprise** (ou d'un raccourci perso). Jamais une commande approchante : presque toute phrase ordinaire dépasse le seuil de suggestion. Le reste est ignoré sans message, écart voulu à « commandes non comprises toujours signalées ». Un nom mal entendu (« Oui, l'eau ») n'est accepté qu'avec une commande.
- `voice/wake_listener.py` (`WakeListener`) : son propre thread, micro et détecteur Silero (il garde un état). Phrases de plus de 12 s jamais transcrites. Ni texte ni durée des phrases dans le journal. Après « Willow » seul, le micro ouvert est transmis à l'écoute normale (`take()` → `listen(source)`) pour ne pas perdre le début de la commande.
- `app._sync_wake()` décide seul si le micro permanent est ouvert (réglage, pause, plein écran, Willow qui parle ou écoute, fermeture) : l'appeler après tout changement d'état.
- Barre ouverte par « Willow » : sans prendre le clavier (l'utilisateur écrit peut-être ailleurs), refermée seule après 12 s (2 min pour une question).
- Whisper garde sa phrase d'exemple actuelle : deux autres ont été essayées, moins bonnes dans le bruit.

## Décisions validées (V4 : compte et synchronisation)

- Critère de fin : sur deux Willow, on se connecte par e-mail ; un réglage ou une routine changé sur l'un apparaît sur l'autre ; déconnexion et suppression du compte effacent bien les données en ligne ; sans compte, aucun envoi ; tous les tests passent.
- Connexion par **code à 6 chiffres** reçu par e-mail (écart au cahier des charges : pas de lien magique, qui devrait revenir du navigateur jusqu'à Willow).
- Supabase appelé en Python pur (`urllib`), **sans nouvelle dépendance**. Jeton de session chiffré par Windows (DPAPI, pywin32), jamais journalisé, l'adresse e-mail non plus.
- Réglage par réglage, le changement le plus récent gagne. Les dossiers interdits et les réglages propres au PC ne partent jamais.
- Historique synchronisé : option décochée par défaut, sans rien de ce qui est dans un dossier interdit. Pas d'envoi des rapports de bug vers Supabase.
- Dans Willow, seulement l'adresse du projet et la clé **publique** ; jamais de clé secrète, ni dans le dépôt, ni dans les outils.
- Plan en 6 étapes : 1 projet Supabase · 2 connexion · 3 synchronisation · 4 page Compte et assistant · 5 historique en option · 6 finitions et recette (4.0.0).
- État : étape 1 écrite (`tools/supabase.sql`, `tools/check_supabase.py`, guide `docs/supabase.md`), **pas encore vérifiée en ligne** : le propriétaire doit créer le projet.
- Étapes 2 et 3 écrites, testées sur un faux Supabase seulement (`tests/cloud_fakes.py`), **pas encore essayées en ligne**. `SUPABASE_URL` et `SUPABASE_KEY` (`willow/__init__.py`) sont vides : le compte est éteint tant que l'étape 1 n'est pas vérifiée.
- `core/cloud.py` : `CloudClient` (code, jetons, réglages), redirections refusées, `SessionStore` (`session.bin`, DPAPI). `core/sync.py` : règles, sans réseau, `SyncState` (`sync.json` : dernière valeur commune et heure des changements). `ui/account.py` : `AccountService`, un seul thread réseau, réglages changés seulement dans le thread de l'interface et jamais sous une fenêtre modale.
- Synchronisation : 10 s après le démarrage, à la connexion, 5 s après un changement, puis toutes les 30 min. Raccourcis perso fusionnés un par un. Première connexion : la valeur en ligne gagne, les raccourcis des deux côtés sont gardés, un historique désactivé d'un côté le reste. L'heure du serveur corrige une horloge de PC fausse.
- Étape 4 écrite : page Compte (`ui/panel/account_page.py`), **absente du panneau tant que `SUPABASE_URL` est vide** ; suppression du compte au second clic. Dans l'assistant, « J'ai déjà un compte » enregistre les choix et ouvre cette page. `tests/test_account_page.py` passe le critère de fin par de vrais clics, sur le faux Supabase.
- `conftest.py` interdit `cloud._open` et vide `account.SUPABASE_URL`.
- Avant de lancer toute la suite de tests, regarder si le propriétaire joue : limiter alors les cœurs et le nombre de groupes. Un PC saturé fait aussi échouer des tests à la voix.

## Méthode de travail

- Version par version, et dans chaque version étape par étape. On vérifie que l'étape marche avant de passer à la suite.
- **Un commit git à la fin de chaque étape.**
- Tests : chaque formulation FR et EN du tableau des commandes doit donner la bonne intention (`tests/`).
- Ne pas écrire de code d'une étape tant que le plan n'est pas validé par le propriétaire.
