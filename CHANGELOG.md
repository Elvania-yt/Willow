# Changelog

Ce qui change pour l'utilisateur, version par version, la plus récente en premier. Les raisons et les détails techniques sont dans [docs/decisions/](docs/decisions/README.md). Les versions à partir de la 2.9.0 sont publiées sur [GitHub](https://github.com/Elvania-yt/Willow/releases).

## Non publié

### Ajouté

- Plusieurs commandes en une phrase : « ouvre Steam puis Spotify », « open Steam then Spotify ».
- « Attends que Steam soit prêt », « attends 10 secondes » et « clique sur Jouer dans Minecraft Launcher », à dire ou à écrire comme étapes d'une routine. Un bouton d'achat ou de suppression n'est jamais activé.
- « Lance Minecraft » ouvre le launcher, attend, puis active le bouton « Jouer ».
- « Envoie j'arrive dans dix minutes à Paul » : Willow envoie le message par Signal, après un « oui ». Les contacts se règlent dans une nouvelle page du panneau et restent sur ce PC.
- « Laisse tomber » arrête une attente ou une routine en cours.

### Modifié

- Heure : Willow répond « 14 heures 30 » au lieu de « 14 h 30 ».
- Historique : la phrase d'un rappel (ajouté ou annulé) n'y est plus notée, et celles déjà notées sont effacées.

### Corrigé

- Une erreur est signalée par une notification quand la barre s'est refermée entre-temps (une appli s'est ouverte devant).
- Rappels : le texte est gardé tel que tu l'as dit. Un texte long n'est plus coupé, l'article du début reste (« le garage »), et « demander » ne devient plus « mander ».

### En préparation (éteint, invisible dans Willow)

- Compte et synchronisation des réglages et des raccourcis perso (V4) : connexion par code reçu par e-mail, page Compte, « J'ai déjà un compte » au premier lancement.

## 3.1.0 (24/12/2026)

### Ajouté

- Mot d'éveil : « Willow, ouvre Spotify » d'une traite, ou « Willow », puis la commande. Éteint par défaut (Réglages → Voix → Mode d'écoute).
- Signal de réveil au choix : contour de la barre, petit son, ou « Oui ? ».
- Sensibilité réglable (basse, moyenne, haute).
- Pause de l'écoute permanente quand une appli est en plein écran.

## 3.0.2 (23/12/2026)

### Corrigé

- Désinstallation : le bouton Fermer et la croix de la fenêtre ne répondaient pas, et le dossier de Willow restait sur le disque.

## 3.0.1 (23/12/2026)

### Modifié

- L'installation attend un clic sur Installer.
- « Supprimer aussi mes données » demande un second clic, avec un avertissement.

### Corrigé

- La case « Créer un raccourci sur le bureau » était grisée.
- Le dossier d'installation n'était pas effacé à la désinstallation.

## 3.0.0 (22/12/2026)

### Ajouté

- Raccourci sur le bureau en option à l'installation (décoché par défaut).
- Bouton « Guide d'utilisation » dans Réglages → Aide.

## 2.9.1 (22/12/2026)

### Ajouté

- Fermer une appli : « ferme Spotify », « quitte Word », « ferme la fenêtre ».
- Beaucoup plus de formulations : « éteins mon PC », « mets un timer de 5 minutes », « monte le son à 80 »…
- Les jeux dont le raccourci est seulement sur le bureau (Epic…) se lancent aussi.

### Corrigé

- Un micro faible ou réglé trop bas est entendu.
- Les fichiers trouvés s'ouvrent aussi sur un Windows en français, et les dossiers interdits sont respectés dans les résultats.
- L'installation PowerShell rend la main dès que Willow est installé.

### Sécurité

- Un « oui » prononcé trop bas ne confirme jamais une action : Willow redemande.

## 2.9.0 (21/12/2026)

Première version publiée.

### Ajouté

- Installation en une ligne PowerShell, sans droits administrateur, et désinstallation depuis Windows.
- Mises à jour depuis Réglages → Aide, avec retour à l'ancienne version en cas d'échec.
- « Signaler un problème » écrit à l'adresse du créateur.

## 2.0.0 (20/12/2026)

### Ajouté

- Raccourcis perso : alias (une étape) et routines (plusieurs), créés, modifiés, testés et supprimés dans les réglages.
- « Quand je dis X, fais Y », « mes raccourcis », « supprime le raccourci X ».

## 1.5.0 (19/12/2026)

### Ajouté

- Commandes à la voix par le raccourci, en français et en anglais, entièrement sur le PC.
- Réponses parlées, questions et confirmations à la voix, sons d'écoute.
- Réglages de la voix dans le panneau et l'assistant du premier lancement.

## 1.0.0 (16/12/2026)

### Ajouté

- Barre de texte ouverte par un raccourci global, icône de la barre des tâches, panneau de réglages, assistant du premier lancement.
- Commandes en français et en anglais : applis, sites web, fichiers, musique, volume, luminosité, verrouiller, éteindre et redémarrer (avec confirmation), heure, date, minuteurs, rappels.
- Tolérance aux fautes, suggestions, apprentissage des choix.
- Dossiers interdits, historique désactivable, trois personnalités, démarrage avec Windows.
