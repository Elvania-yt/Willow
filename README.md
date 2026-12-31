# Willow

Willow est un assistant pour Windows. Tu lui parles ou tu lui écris une commande, et il ouvre tes applis, trouve tes fichiers, pilote le PC, donne l'heure et te rappelle des choses. Tout reste sur ton PC.

Version 3.1 : les commandes se disent à voix haute, après le raccourci ou en appelant Willow par son nom (« Willow, ouvre Spotify »), ou se tapent au clavier. Tu peux créer tes propres raccourcis (« quand je dis mode jeu, ouvre Steam ») et des routines de plusieurs étapes. Willow s'installe en une ligne, sans droits administrateur, et se met à jour tout seul après ton accord.

## Installer Willow

Pour installer Willow sur un PC (le tien ou celui d'un proche), suis le guide [docs/installation.md](docs/installation.md) : une ligne à coller dans PowerShell, ou un zip à débloquer puis extraire.

## Mettre à jour

Willow te prévient par une bulle quand une nouvelle version existe. Réglages → Aide → **Installer** : il la télécharge, vérifie qu'elle est intacte, puis se relance. Tes réglages sont gardés, et si la nouvelle version ne démarre pas, il revient tout seul à l'ancienne.

## Lancer Willow (version de développement)

- Double-clic sur **`Willow.pyw`**, dans `C:\Projets\Willow`. Aucune fenêtre noire ne s'ouvre.
- Ou bien, dans PowerShell, depuis `C:\Projets\Willow` : `.venv\Scripts\python.exe -m willow`.

Au premier lancement, un assistant demande la langue, le raccourci, le démarrage avec Windows, les dossiers interdits et les réglages de la voix (mode, micro, téléchargement des modèles). Ensuite, Willow vit dans la zone de notification : c'est la petite feuille près de l'horloge.

- **`Ctrl+Alt+Espace`** ouvre la barre et écoute (« Je t'écoute… », avec un petit son). Dis ta commande : Willow s'arrête d'écouter tout seul quand tu te tais, puis l'exécute.
- Pour écrire à la place, tape simplement : l'écoute s'arrête dès la première lettre. Entrée envoie la commande. Échap ferme la barre. Les flèches haut et bas rappellent les commandes précédentes.
- Quand la barre est déjà ouverte (une question affichée), le raccourci réécoute. Pendant une écoute, il ferme la barre.
- **Clic gauche sur la feuille** : met Willow en pause, ou le réveille.
- **Clic droit sur la feuille** : ouvre la barre, les réglages, ou quitte Willow.

Quand une commande réussit, Willow ne dit rien et fait l'action. Il répond seulement aux questions et en cas de problème. Si tu lui as parlé, il répond à voix haute ; si tu as écrit, il répond par écrit.

## Appeler Willow par son nom

Par défaut, Willow n'écoute qu'après le raccourci. Pour lui parler sans toucher au clavier, choisis **Toujours à l'écoute** dans Réglages → Voix → Mode d'écoute.

- **D'une traite** : « Willow, ouvre Spotify », « Willow, quelle heure est-il ? ». Tes raccourcis perso marchent aussi.
- **En deux temps** : « Willow », puis ta commande. Tu peux enchaîner sans attendre.
- La barre s'ouvre sans te prendre le clavier, et se referme toute seule.
- Willow n'écoute pas son nom quand il parle, quand il est en pause, ni pendant un jeu ou un film en plein écran (réglable). Le raccourci marche toujours en plein écran.
- Après « Willow », une phrase qu'il ne comprend pas est ignorée sans message : sinon, il réagirait à des conversations ordinaires.

## Ce que Willow sait faire

| Domaine | Exemples |
| --- | --- |
| Applis | « ouvre Spotify », « lance Word », « lance le jeu Minecraft », « ouvre Steam puis Spotify » |
| Messages (Signal) | « envoie j'arrive dans dix minutes à Paul », « envoie un message à Léa : la porte est ouverte », « send I'm on my way to Paul » |
| Attendre et cliquer | « attends que Steam soit prêt », « attends 10 secondes », « clique sur Jouer dans Minecraft Launcher » |
| Sites | « ouvre YouTube », « cherche recette crêpes », « cherche chats drôles sur YouTube » |
| Fichiers | « trouve mon CV », « ouvre la facture de mars », « cherche mes photos de vacances », « trouve budget partout » |
| PC | « monte le son », « monte le son à 80 », « baisse le volume de 10 », « coupe le son », « luminosité à 50 », « verrouille », « éteins l'ordinateur », « redémarre le PC » |
| Musique | « pause », « suivant », « précédent », « change de musique », « mets la musique » (touches multimédia : un lecteur doit être ouvert) |
| Fermer une appli | « ferme Spotify », « quitte Word », « ferme la fenêtre » (comme la croix : l'appli peut proposer d'enregistrer) |
| Heure et minuteurs | « quelle heure est-il », « on est quel jour », « mets un minuteur de 10 minutes », « réveille-moi dans 20 minutes », « combien de temps il reste », « annule le minuteur » |
| Rappels | « rappelle-moi d'appeler Léa à 18h », « rappelle-moi demain matin de payer le loyer », « mes rappels », « annule le rappel loyer » |
| Raccourcis perso | « quand je dis mode jeu, ouvre Steam », « mes raccourcis », « supprime le raccourci mode jeu », « comment marchent les raccourcis » |
| Willow | « qu'est-ce que tu sais faire ? », « Willow, pause », « Willow, éteins-toi », « ouvre les réglages », « laisse tomber » |

Toutes les commandes marchent aussi en anglais : « open Spotify », « find my resume », « remind me to call mom at 6pm »…

Quelques détails :
- **Confirmations** : Willow demande toujours avant d'éteindre, de redémarrer ou de verrouiller le PC. Tu réponds « oui », « non » ou « laisse tomber ». À la voix, il réécoute tout seul ta réponse et n'accepte qu'un « oui » net : au moindre doute, il redemande (deux fois au plus), puis laisse tomber sans rien faire.
- **Plusieurs réponses possibles** : Willow affiche une liste. Tu choisis en cliquant ou en tapant « 2 », « le deuxième » ou le nom. Il retient ton choix pour la fois suivante.
- **Fautes de frappe** : quand Willow n'est pas sûr, il demande « Tu voulais dire… ? ».
- **Raccourcis perso** : une phrase à toi qui lance une commande (un alias), ou plusieurs commandes à la suite avec des attentes (une routine, par exemple « mode travail » : ouvre Word, attends 3 s, volume à 30, ouvre Discord). Les alias se créent à la parole (« quand je dis X, fais Y ») ou dans les réglages ; les routines, dans les réglages. Ta phrase passe avant les commandes de Willow. Une action risquée (éteindre le PC…) est confirmée une seule fois, avant la première étape. Si une étape échoue, la routine s'arrête et Willow dit laquelle (« étape 2 sur 4 »).
- **Plusieurs commandes à la suite** : relie-les par « puis » (« then »). Willow s'arrête à la première qui échoue. « Laisse tomber » arrête une attente en cours.
- **Cliquer** : Willow n'active qu'un bouton qui porte exactement ce nom, et seulement s'il est seul. Jamais un bouton d'achat, de paiement ou de suppression.
- **Messages** : ajoute d'abord la personne dans Réglages → Contacts, avec son numéro Signal. Willow relit le message et attend ton « oui », puis vérifie la conversation avant d'envoyer. S'il a un doute, il n'envoie rien et te le dit. L'écran doit être allumé.
- **Jeux** : Willow lance un jeu par son raccourci (Steam, Epic…). Pour Minecraft, il ouvre le launcher, attend, puis active « Jouer ».
- **Minuteurs et rappels** : une bulle Windows s'affiche quand c'est l'heure. Les minuteurs sont perdus si Willow s'arrête. Les rappels sont gardés : un rappel passé pendant que le PC était éteint s'affiche au démarrage suivant.

## Réglages

Ouvre les réglages par le clic droit sur la feuille, ou tape « ouvre les réglages ».

- **Voix** : modèles de la voix (téléchargement), mode d'écoute (raccourci, toujours à l'écoute ou texte seulement), sons d'écoute, mot d'éveil (sensibilité, pause en plein écran, signal : animation, son, « Oui ? »), micro et son test, réponses parlées, voix française (Siwis ou Tom), vitesse, et un bouton pour écouter un exemple.
- **Raccourcis perso** : la liste de tes raccourcis, avec Ajouter, Modifier et Supprimer. Dans la fenêtre d'un raccourci : son nom, ses phrases (une par ligne) et ses étapes (commandes ou attentes, à remettre dans l'ordre avec les flèches). « Tester » montre ce que Willow comprend de chaque étape, sans rien lancer.
- **Général** : langue, raccourci, démarrage avec Windows et bouton pour éteindre Willow. Le démarrage avec Windows peut être différé (30 s par défaut), immédiat ou désactivé.
- **Personnalité** : ton sobre, majordome ou décontracté.
- **Fichiers** : les dossiers interdits. Willow n'y cherche jamais et ne les note nulle part.
- **Confidentialité** : historique et apprentissage (activé ou non), et un bouton pour effacer l'historique.
- **Aide** : la version, le guide d'utilisation (cette page), « Signaler un problème », les journaux d'erreurs et les **mises à jour** (Rechercher, Installer, et « Vérifier au démarrage » pour tout couper).

## Vie privée

- Willow n'envoie rien sur Internet, sauf une question à GitHub, au plus une fois par jour : « y a-t-il une nouvelle version ? ». Rien de personnel n'y est joint, et ça se coupe dans Réglages → Aide. Une mise à jour ne se télécharge que si tu cliques sur « Installer ». Les sites que tu lui demandes d'ouvrir s'ouvrent dans ton navigateur.
- La voix marche sans Internet. Seul le téléchargement des modèles (environ 440 Mo, une seule fois, quand tu cliques sur « Télécharger ») passe par Internet, depuis Hugging Face.
- Le micro n'est ouvert que pendant une écoute, sauf si tu choisis « Toujours à l'écoute » : il reste alors ouvert (Windows affiche son icône), et ce qui ne s'adresse pas à Willow est oublié aussitôt. Ce choix ne vaut que pour ce PC. Le son n'est jamais enregistré, ni sur le disque ni dans le journal.
- Ses données sont dans `%APPDATA%\Willow` :
  - `settings.json` pour les réglages ;
  - `willow.db` pour les rappels, l'historique et l'apprentissage ;
  - `logs\` pour les journaux d'erreurs.
- Le journal ne contient jamais de nom de fichier, de chemin, ni le texte de tes rappels ou de tes raccourcis.

## En cas de souci

- **Le raccourci ne marche pas** : une autre appli l'utilise peut-être. Willow le signale par une bulle. Change le raccourci dans Réglages → Général.
- **Une appli récemment installée n'est pas trouvée** : quand Willow ne trouve rien, il relit la liste des applis installées (au plus une fois toutes les 10 minutes). Réessaie un peu plus tard, ou relance Willow.
- **Un fichier n'est pas trouvé** : Willow utilise l'index de recherche de Windows, qui couvre surtout tes dossiers perso. Pour chercher ailleurs, ajoute « partout » à ta commande.
- **Willow ne m'entend pas** : vérifie le micro choisi dans Réglages → Voix, et fais « Tester » (la barre doit bouger quand tu parles). Si les modèles ne sont pas installés, le raccourci ouvre seulement la barre de texte.
- **Willow ne répond pas à son nom** : vérifie que le mode « Toujours à l'écoute » est choisi, que Willow n'est pas en pause et qu'aucune appli n'est en plein écran. Fais une petite pause après ta phrase, il répond une à deux secondes plus tard. Sinon, monte la sensibilité. « Éteins l'ordinateur » est parfois mal entendu : essaie « éteins le PC ».
- **Willow réagit pour rien** : baisse la sensibilité.
- **Un raccourci ne marche pas** : ouvre Réglages → Raccourcis perso, modifie-le et clique sur « Tester » : une étape marquée ✗ n'est pas comprise. Pendant une attente, Willow finit la routine avant de traiter une autre commande.
- **Willow comprend mal** : parle normalement, après le petit son. Vérifie aussi le volume du micro dans Windows (Paramètres → Système → Son → Entrée) : Willow amplifie un micro faible, mais un bon réglage aide. Tu peux toujours taper la commande à la place.
- **Signaler un problème** : Réglages → Aide → Signaler. Joins le fichier `willow.log` à l'e-mail.

## Pour le développement

- Tests : `.venv\Scripts\python.exe -m pytest`.
- Ce qu'une appli ouverte montre à Willow (boutons, champs), sans rien cliquer : `.venv\Scripts\python.exe tools\inspect_app.py "Minecraft Launcher"`.
- Paquet : `.venv\Scripts\python.exe tools\build.py` (dossier `build\Willow-<version>`), puis `tools\verify_bundle.py` pour lancer tous les tests avec le Python du paquet.
- Version à publier : `.venv\Scripts\python.exe tools\release.py --repo pseudo/Willow` (zip, empreinte et `install.ps1` dans `dist\`).
- Publication : `$env:GITHUB_TOKEN = "..."` puis `.venv\Scripts\python.exe tools\publish.py`. Le script vérifie que tout concorde (empreinte, dépôt connu du paquet, commit déjà poussé, version absente), affiche un résumé et attend « oui ». La version reste en brouillon jusqu'à ce que tous les fichiers soient envoyés.
- Les règles du projet sont dans `CLAUDE.md`, les décisions dans `docs\decisions\`, l'historique des versions dans `CHANGELOG.md`, et le cahier des charges dans `docs\cahier-des-charges.md`.
