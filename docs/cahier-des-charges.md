# Cahier des charges — Projet Willow

Dec 14, 2026 · @Elvania

## Vue d'ensemble

Willow est un assistant pour Windows qui ouvre des applis, trouve des fichiers et pilote le PC, à la voix ou par écrit. Il est destiné à son créateur et à quelques proches, chacun l'installant sur son propre ordinateur.

**Principes**

- **Local d'abord** : Willow fonctionne entièrement hors ligne. Le compte et la synchronisation sont facultatifs.
- **Intelligence basique en V1** : des mots-clés tolérants aux fautes, en français et en anglais. L'architecture prévoit dès le départ de brancher plus tard une IA locale ou en ligne.
- **Tout est réglable** : chaque comportement important se règle dans le panneau de contrôle.
- **Prudent** : confirmation avant les actions irréversibles, dossiers interdits respectés partout.
- **Discret** : rien n'est affiché quand une action réussit, seules les erreurs et les réponses à des questions le sont.
- **Extensible** : chaque action est un plugin indépendant.

## Stack technique

Willow est écrit en Python 3.11+ pour Windows 10 et 11, avec une interface au style Windows 11. Les choix ci-dessous sont des propositions : Claude Code peut les ajuster s'il justifie le changement.

| Besoin | Outil proposé | Version |
| --- | --- | --- |
| Interface (panneau, barre de texte, animation) | PySide6 + PySide6-Fluent-Widgets (effet Mica, suit le thème clair/sombre de Windows) | V1 |
| Icône dans la barre des tâches | QSystemTrayIcon (PySide6) | V1 |
| Raccourci clavier global | bibliothèque `keyboard` ou API Windows `RegisterHotKey` | V1 |
| Tolérance aux fautes | RapidFuzz | V1 |
| Recherche d'applis | raccourcis .lnk du menu Démarrer + applis du Store (`shell:AppsFolder`) | V1 |
| Recherche de fichiers | index de recherche Windows (Windows Search via ADO/OLE DB), avec repli sur un parcours limité | V1 |
| Volume, médias | pycaw + touches multimédia virtuelles | V1 |
| Luminosité | screen-brightness-control | V1 |
| Réglages et historique | JSON pour les réglages, SQLite pour l'historique, dans `%APPDATA%\Willow` | V1 |
| Mot d'éveil « Willow » | openWakeWord, avec un modèle personnalisé à entraîner | V1.5 |
| Transcription voix → texte | faster-whisper (local, français et anglais) | V1.5 |
| Voix de réponse | Piper (local, naturel), avec la voix Windows (SAPI) en repli | V1.5 |
| Paquet et installeur | PyInstaller en mode dossier (jamais « onefile ») + Inno Setup | V3 |
| Compte et synchronisation | Supabase (auth par lien magique + base de données) | V4 |

**Pourquoi Python** : c'est le langage où la voix, l'IA et le MCP ont le plus de bibliothèques prêtes, donc celui qui permet le Willow le plus complet. En contrepartie, il consomme plus de mémoire (150 à 300 Mo, ordre de grandeur), l'installeur est plus lourd et les antivirus s'en méfient davantage. C# aurait donné un Willow plus léger et plus natif, mais moins riche.

## Architecture

Toute commande, tapée ou dite, devient du texte, puis le cerveau la traduit en intention et l'envoie au plugin concerné.

*Diagram: Chaque commande passe par le cerveau, puis par un plugin (architecture de Willow · 2 entrées, 1 cerveau, 8 plugins)*

Le cerveau est le seul élément à changer quand on passera à une IA locale ou en ligne : les entrées, les plugins et les réponses restent identiques.

## Commandes et actions

Chaque ligne est un plugin. Chaque commande doit accepter plusieurs formulations, en français et en anglais, et tolérer les fautes de frappe ou de transcription.

| Plugin | Exemples FR | Exemples EN | Comportement | Version |
| --- | --- | --- | --- | --- |
| Applis | « ouvre Spotify », « lance Word » | « open Spotify », « launch Word » | Correspondance approximative sur les applis installées. Si aucune correspondance sûre : suggestion (« tu voulais dire Spotify ? »). | V1 |
| Fichiers | « trouve mon CV », « ouvre la facture de mars » | « find my resume » | 1 résultat : l'ouvre. Plusieurs : liste dans la barre de texte (V1), puis question à voix haute avec réponse par numéro ou par nom (V1.5). Recherche sur tout le disque C: ; les dossiers perso sont classés en premier et les fichiers système (Windows, Program Files, AppData) masqués, sauf demande explicite. Jamais dans un dossier interdit. | V1 |
| Sites web | « ouvre YouTube », « cherche recette crêpes » | « open YouTube », « search crepe recipe » | Sites connus ouverts dans le navigateur par défaut ; sinon recherche web. | V1 |
| Contrôle du PC | « monte le son », « luminosité à 50 », « verrouille », « éteins l'ordinateur » | « volume up », « lock », « shut down the computer » | Éteindre, redémarrer et verrouiller demandent une confirmation. | V1 |
| Musique | « pause », « suivant », « précédent » | « pause », « next », « previous » | Touches multimédia de Windows : marche avec Spotify, YouTube, etc. | V1 |
| Infos rapides | « quelle heure est-il », « minuteur 10 minutes », « rappelle-moi d'appeler Léa à 18h » | « what time is it », « set a timer » | Les minuteurs sont perdus si Willow ou le PC s'arrête. Les rappels sont sauvegardés : un rappel manqué pendant que le PC était éteint s'affiche au démarrage suivant. | V1 |
| Willow lui-même | « Willow, pause », « Willow, éteins-toi », « laisse tomber », « qu'est-ce que tu sais faire ? » | « Willow, pause », « shut down », « never mind », « what can you do? » | Voir Comportements clés. | V1 / V1.5 |
| Alias et routines | « lance mon jeu », « mode travail » | « work mode » | Définis dans le panneau. | V2 |

**Point d'attention** : « éteins-toi » (Willow) et « éteins l'ordinateur » (PC) se ressemblent. La règle est que toute commande sans objet explicite (« ordinateur », « PC », « computer ») s'applique à Willow. L'extinction du PC reste de toute façon soumise à confirmation.

## Panneau de contrôle

Le panneau s'ouvre depuis l'icône de la barre des tâches ou par « Willow, ouvre les réglages ». Il est organisé en sections, avec les valeurs par défaut ci-dessous.

| Section | Réglage | Options | Par défaut | Version |
| --- | --- | --- | --- | --- |
| Général | Démarrage avec Windows | Différé (délai réglable) / immédiat / jamais | Différé, 30 s | V1 |
| Général | Langue | Français / anglais | Langue de Windows | V1 |
| Général | Raccourci de la barre de texte | Combinaison au choix | Choisi à l'installation, alerte si conflit | V1 |
| Général | Bouton « Éteindre Willow » | — | — | V1 |
| Écoute | Mode d'écoute | Toujours à l'écoute (mot d'éveil) / raccourci uniquement | Raccourci uniquement | V1.5 |
| Écoute | Sensibilité du mot d'éveil | Curseur | Moyenne | V1.5 |
| Écoute | Micro | Liste des micros | Micro par défaut | V1.5 |
| Écoute | Pause automatique en plein écran | Oui / non | Oui | V1.5 |
| Réveil | Signal de réveil | Animation / son / réponse « Oui ? », cumulables | Animation | V1.5 |
| Voix | Voix, vitesse | Liste des voix Piper et Windows | Une voix Piper française | V1.5 |
| Personnalité | Ton | Sobre / majordome / décontracté | Sobre | V1 |
| Intelligence | Niveau | Basique (seul actif en V1) ; IA locale et IA en ligne grisées « bientôt » | Basique | V1 |
| Fichiers | Dossiers interdits | Liste de dossiers | Aucun | V1 |
| Confidentialité | Historique et apprentissage | Activer / désactiver, bouton « Effacer l'historique » | Activé | V1 |
| Raccourcis perso | Alias et routines | Éditeur | Vide | V2 |
| Compte | Connexion, synchronisation, suppression du compte | Voir Compte et synchronisation | Non connecté | V4 |
| Aide | Version, « Signaler un problème », guide | — | — | V1 / V3 |

## Comportements clés

**Démarrage**

- Par défaut, Willow se lance 30 secondes après l'ouverture de la session, pour ne pas ralentir Windows. Le délai se règle, et le lancement auto peut être désactivé.
- Un raccourci sur le bureau et dans le menu Démarrer permet de le relancer à la main.

**Barre de texte et raccourci**

- La barre s'ouvre en bas à droite, comme une bulle au-dessus de l'icône Willow. Elle s'adapte si la barre des tâches est en haut ou sur le côté, et s'ouvre sur l'écran où se trouve la souris.
- Le raccourci est choisi dans l'assistant d'installation. Si Windows refuse la combinaison (déjà prise par une autre appli), Willow prévient et propose d'en choisir une autre.
- Willow avertit aussi quand la combinaison fait partie d'une liste intégrée de raccourcis Windows connus (Win+E, Alt+Tab, Win+Espace…).
- Le même contrôle s'applique quand on change le raccourci dans le panneau.

**Trois états**

1. **Actif** : écoute selon le mode choisi, barre de texte disponible.
2. **En pause** (« Willow, pause », « arrête d'écouter », ou clic sur l'icône) : Willow reste ouvert mais coupe le micro. La barre de texte reste utilisable. On le réactive d'un clic sur l'icône ou par le raccourci.
3. **Éteint** (« Willow, éteins-toi », bouton dans le panneau, clic droit sur l'icône → Quitter) : le programme se ferme. Seul le raccourci du bureau ou du menu Démarrer peut le relancer.

**Réponses**

- Commande tapée : réponse à l'écrit uniquement, dans la barre de texte.
- Commande vocale : réponse à voix haute, et à l'écrit si la barre est ouverte.
- Action réussie : rien n'est affiché (« Spotify ouvert » est implicite).
- Question (heure, date…) : toujours une réponse.
- Erreur ou commande non comprise : toujours signalée, avec une suggestion quand c'est possible.

**Sécurité**

- Éteindre, redémarrer ou verrouiller le PC demande une confirmation (« Tu confirmes ? » à la voix, bouton à l'écrit).
- Les dossiers interdits sont exclus de toutes les recherches et ne figurent jamais dans l'historique.
- « Laisse tomber » / « never mind » annule la commande en cours.

**Robustesse**

- Un plugin qui plante ne fait jamais tomber Willow : l'erreur est attrapée, journalisée, et un message clair s'affiche.
- Toutes les erreurs vont dans un journal local (`%APPDATA%\Willow\logs`) avec la version de Willow.

## Compte et synchronisation

Le compte est facultatif et arrive en V4. Il permet de retrouver ses réglages sur un autre ordinateur. Sans compte, Willow fonctionne entièrement.

- **Connexion** : par adresse e-mail avec un lien magique, sans mot de passe, via Supabase.
- **Déconnexion** et **suppression du compte et des données en ligne** : deux boutons dans le panneau.

| Donnée | Synchronisée | Raison |
| --- | --- | --- |
| Réglages du panneau | Oui | Utile et sans risque |
| Alias et routines | Oui | Utile et sans risque |
| Personnalité, voix, langue | Oui | Utile et sans risque |
| Historique | Non par défaut, option à cocher | Contient des noms de fichiers perso, et les fichiers diffèrent d'un PC à l'autre |
| Dossiers interdits | Non | Les chemins sont propres à chaque machine |

Avant la V4, le code doit déjà regrouper les réglages synchronisables dans un même module, pour que la synchronisation s'ajoute sans réécriture.

## Distribution, mises à jour et bugs

Chaque proche installe Willow sur son PC avec un installeur classique. Willow se met ensuite à jour tout seul.

**Installeur**

- PyInstaller en mode dossier, emballé par Inno Setup. Jamais de .exe « onefile », qui déclenche plus de fausses alertes antivirus.
- Pas de signature de code pour l'instant : un court guide (2 captures d'écran) explique le message SmartScreen, « Informations complémentaires » puis « Exécuter quand même ».

**Premier lancement**

- Un assistant guide la configuration : langue, raccourci, mode d'écoute, test du micro, dossiers interdits.

**Mises à jour**

- Les versions sont publiées sur GitHub Releases.
- Au démarrage, Willow vérifie s'il existe une version plus récente, la télécharge et propose de l'installer.

**Signaler un problème**

- Un bouton dans le panneau ouvre un e-mail prérempli vers l'adresse du créateur, avec le journal d'erreurs en pièce jointe et le numéro de version.
- En V4, le rapport pourra partir directement vers Supabase en un clic.
- Le numéro de version est visible dans le panneau, section Aide.

## Feuille de route

La V1 livre un Willow complet à l'écrit ; chaque version suivante ajoute une couche sans casser la précédente.

*Diagram: Willow se construit en 5 étapes, chacune utilisable seule (feuille de route · 5 versions, 1 critère de fin chacune)*

On ne passe à la version suivante que lorsque son critère de fin est atteint.

**Piste après la V4 : V5, Willow intelligent et MCP**

- Niveau IA locale (Ollama) ou en ligne, branché sur l'interface du cerveau sans toucher aux plugins.
- Willow devient client MCP grâce au SDK Python officiel, pour gagner des capacités sans les coder : Windows-MCP (interface Windows, fenêtres, PowerShell), musique, agenda, e-mail…
- Chaque serveur MCP s'active un par un dans le panneau, et toute action sensible demande confirmation (PowerShell peut tout faire sur le PC).
- Plus tard, Willow peut aussi exposer ses propres plugins comme serveur MCP, pour être piloté par Claude Desktop ou d'autres assistants.

## Consignes pour Claude Code

Travailler version par version, et dans chaque version étape par étape, en vérifiant que tout marche avant de passer à la suite.

1. Commencer par le squelette : boucle principale, icône de la barre des tâches, barre de texte, chargement des réglages, journal d'erreurs.
2. Ajouter le « cerveau » basique et le système de plugins, puis les plugins un par un, en commençant par Applis.
3. Construire le panneau de contrôle au fur et à mesure des réglages.
4. Écrire des tests pour la reconnaissance des commandes : chaque formulation FR et EN du tableau doit donner la bonne action.

**Conventions**

- Un plugin = un fichier dans `plugins/`, avec la liste de ses formulations FR et EN, une fonction d'exécution et l'indication « confirmation requise » ou non.
- Le « cerveau » est derrière une interface commune (texte → intention + paramètres), pour qu'une IA locale ou en ligne puisse remplacer le niveau basique sans toucher aux plugins.
- Tous les textes affichés ou prononcés passent par des fichiers de traduction FR/EN, déclinés selon la personnalité choisie.
- Aucun envoi réseau en V1 à V3, sauf la vérification des mises à jour.
- Ne jamais écrire dans les dossiers de l'utilisateur ; les données de Willow vivent dans `%APPDATA%\Willow`.
- Demander avant d'ajouter une dépendance qui n'est pas dans la stack technique.

**Outils conseillés pour le développement**

- Brancher Windows-MCP sur Claude Code pour qu'il lance Willow, clique dans le panneau et vérifie lui-même l'interface.
- Utiliser des sous-agents spécialisés : un testeur (chaque formulation FR/EN déclenche le bon plugin), un relecteur sécurité (confirmations, dossiers interdits), et un agent par plugin pour travailler en parallèle.
