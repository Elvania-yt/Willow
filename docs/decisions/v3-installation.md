# V3 : installation et mises à jour

**État : terminée (3.0.2, 23/12/2026).** Dépôt public : Elvania-yt/Willow.

## Décisions

- Critère de fin (validé le 22/12/2026) : un proche installe Willow en une ligne, le met à jour depuis les réglages et le désinstalle, sans droits administrateur et sans blocage de Windows ; tous les tests passent.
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

## Paquet

- `tools\build.py` construit `build\Willow-<version>` (≈ 314 Mo : PySide6 « Essentials » seul et allégé, sans Addons ni WebEngine), et vérifie l'empreinte et la signature PSF de `python.exe`/`pythonw.exe`.
- Version de Python embarquée = celle de `.venv` (empreinte à ajouter dans `EMBED_SHA256` à chaque changement).
- `tools\verify_bundle.py` lance toute la suite de tests avec le Python du paquet (copie + pytest + QtTest).
- **Limite des 260 caractères** : aucun chemin du paquet ne dépasse 120 caractères (vérifié par `build.py` ; outils d'onnxruntime et dossiers de tests retirés).
- Le paquet se reconnaît par `install.bundle_dir()` (4 niveaux au-dessus de `core/install.py`).

## Installation et désinstallation

- `core/install.py` (`Layout`, `System` remplaçable, `install`, `switch_to`, `uninstall`), fenêtres `ui/installer.py`, entrée `python -m willow --install [--no-launch]` / `--uninstall`.
- Un Willow ouvert est prié de se fermer par le canal local (message `quit`).
- Icône `.ico` fabriquée à l'installation (`icons.ico_bytes`).
- La fenêtre d'installation attend le bouton **Installer** ; une mise à jour démarre seule.
- Effacement du dossier : `delete_later_command` passe une ligne toute faite, `cmd /d /s /c` (`subprocess` échappait les guillemets en `\"`, que cmd ne lit pas). Il est lancé à la fermeture de la fenêtre (`UninstallWindow.clean_up`, dans un `finally`).
- « Supprimer aussi mes données » demande un second clic avec avertissement.
- **Ne jamais nommer un attribut comme une méthode de Qt** : `self.done` cachait `QDialog.done`, et Fermer plantait (renommé `uninstalled` ; `test_windows_never_hide_qt_methods`).
- `conftest.py` interdit les vraies actions de `System` (raccourci, registre, lancement, effacement) dans les tests.

## Distribution et publication

- `tools/release.py` : zip avec `Installer Willow.cmd`, `.sha256`, `install.ps1` en ASCII qui contient l'adresse du zip et son empreinte. `WILLOW_ZIP` et `WILLOW_INSTALL_DRYRUN` pour l'essayer sans réseau ni installation. Guide : `docs/installation.md`.
- `install.ps1` n'utilise jamais `Start-Process -Wait` (il attendrait la fermeture de Willow).
- `GITHUB_REPO` est dans `willow/__init__.py`.
- `tools/publish.py` : API REST GitHub en Python pur (`gh` n'est pas installé) ; jeton dans `GITHUB_TOKEN`, jamais affiché. Il vérifie dist\ (empreinte, `install.ps1`, `GITHUB_REPO` du zip = dépôt), git propre, commit déjà poussé, dépôt public, version absente, demande « oui », crée un brouillon, envoie les fichiers, puis rend la version publique (brouillon supprimé en cas d'échec).
- **Toujours l'accord explicite du propriétaire avant de créer le dépôt, de pousser ou de publier.**

## Mises à jour

- `core/updates.py` : une requête `releases/latest`, rejet des brouillons/préversions et des adresses hors github.com, téléchargement vérifié par empreinte, `unpack` dans `versions/<v>` avec contrôle du dossier racine, des chemins et du manifeste.
- `ui/updater.py` (`UpdateService`) : vérification 60 s après le démarrage, au plus une fois par 24 h, réglage `updates.check` ; rien ne se télécharge sans clic. Carte dans la page Aide.
- L'installation lance la nouvelle version avec `--install --update` ; si elle ne démarre pas (`started_fine`), `roll_back` remet l'ancienne.
- `conftest.py` interdit aussi `updates._open` et `updates.fetch_text`.

## Recettes par le propriétaire

- **22/12/2026, 2.9.0 → 2.9.1** : installation réelle en une ligne PowerShell, puis mise à jour réelle par Réglages → Aide (jonction `current`, registre, menu Démarrer et réglages vérifiés). La 2.9.0 a des bugs corrigés en 2.9.1, et son `install.ps1` attend la fermeture de Willow.
- **23/12/2026, 2.9.1 → 3.0.0** : mise à jour réussie, mais deux bugs, corrigés en 3.0.1 : la fenêtre d'installation démarrait seule et grisait la case du bureau, et le dossier d'installation n'était jamais effacé. Le propriétaire avait aussi coché « Supprimer aussi mes données » par erreur et perdu ses données, d'où le second clic.
- **3.0.1** : installation avec la case du bureau réussie, mais Fermer et la croix de la fenêtre de désinstallation plantaient ; corrigé en 3.0.2.
- **23/12/2026, 3.0.1 → 3.0.2 (finale)** : mise à jour par Réglages → Aide, désinstallation réelle en gardant les données (dossier d'installation entièrement effacé, restes des anciennes versions compris), réinstallation en une ligne avec le raccourci du bureau ; données, modèles et réglages retrouvés, aucune erreur au journal.
