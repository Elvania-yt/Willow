# Willow

Willow est un assistant pour Windows. Tu lui écris une commande, et il ouvre tes applis, trouve tes fichiers, pilote le PC, donne l'heure et te rappelle des choses. Tout reste sur ton PC.

Version 1.0 : les commandes se tapent au clavier. La voix arrive en V1.5.

## Lancer Willow

- Double-clic sur **`Willow.pyw`**, dans `C:\Projets\Willow`. Aucune fenêtre noire ne s'ouvre.
- Ou bien, dans PowerShell, depuis `C:\Projets\Willow` : `.venv\Scripts\python.exe -m willow`.

Au premier lancement, un assistant demande la langue, le raccourci, le démarrage avec Windows et les dossiers interdits. Ensuite, Willow vit dans la zone de notification : c'est la petite feuille près de l'horloge.

- **`Ctrl+Alt+Espace`** ouvre la barre de texte. Tape une commande, puis Entrée. Échap la ferme. Les flèches haut et bas rappellent les commandes précédentes.
- **Clic gauche sur la feuille** : met Willow en pause, ou le réveille.
- **Clic droit sur la feuille** : ouvre la barre, les réglages, ou quitte Willow.

Quand une commande réussit, Willow ne dit rien et fait l'action. Il répond seulement aux questions et en cas de problème.

## Ce que Willow sait faire

| Domaine | Exemples |
| --- | --- |
| Applis | « ouvre Spotify », « lance Word », « lance le jeu Minecraft » |
| Sites | « ouvre YouTube », « cherche recette crêpes », « cherche chats drôles sur YouTube » |
| Fichiers | « trouve mon CV », « ouvre la facture de mars », « cherche mes photos de vacances », « trouve budget partout » |
| PC | « monte le son », « volume à 30 », « coupe le son », « luminosité à 50 », « verrouille », « éteins l'ordinateur », « redémarre le PC » |
| Musique | « pause », « suivant », « précédent » |
| Heure et minuteurs | « quelle heure est-il », « on est quel jour », « minuteur 10 minutes », « combien de temps il reste », « annule le minuteur » |
| Rappels | « rappelle-moi d'appeler Léa à 18h », « rappelle-moi demain matin de payer le loyer », « mes rappels », « annule le rappel loyer » |
| Willow | « qu'est-ce que tu sais faire ? », « Willow, pause », « Willow, éteins-toi », « ouvre les réglages », « laisse tomber » |

Toutes les commandes marchent aussi en anglais : « open Spotify », « find my resume », « remind me to call mom at 6pm »…

Quelques détails :
- **Confirmations** : Willow demande toujours avant d'éteindre, de redémarrer ou de verrouiller le PC. Tu réponds « oui », « non » ou « laisse tomber ».
- **Plusieurs réponses possibles** : Willow affiche une liste. Tu choisis en cliquant ou en tapant « 2 », « le deuxième » ou le nom. Il retient ton choix pour la fois suivante.
- **Fautes de frappe** : quand Willow n'est pas sûr, il demande « Tu voulais dire… ? ».
- **Minuteurs et rappels** : une bulle Windows s'affiche quand c'est l'heure. Les minuteurs sont perdus si Willow s'arrête. Les rappels sont gardés : un rappel passé pendant que le PC était éteint s'affiche au démarrage suivant.

## Réglages

Ouvre les réglages par le clic droit sur la feuille, ou tape « ouvre les réglages ».

- **Général** : langue, raccourci, démarrage avec Windows et bouton pour éteindre Willow. Le démarrage avec Windows peut être différé (30 s par défaut), immédiat ou désactivé.
- **Personnalité** : ton sobre, majordome ou décontracté.
- **Fichiers** : les dossiers interdits. Willow n'y cherche jamais et ne les note nulle part.
- **Confidentialité** : historique et apprentissage (activé ou non), et un bouton pour effacer l'historique.
- **Aide** : la version, « Signaler un problème » et les journaux d'erreurs.

## Vie privée

- Willow n'envoie rien sur Internet. Seuls les sites que tu lui demandes d'ouvrir s'ouvrent dans ton navigateur.
- Ses données sont dans `%APPDATA%\Willow` :
  - `settings.json` pour les réglages ;
  - `willow.db` pour les rappels, l'historique et l'apprentissage ;
  - `logs\` pour les journaux d'erreurs.
- Le journal ne contient jamais de nom de fichier, de chemin ni le texte de tes rappels.

## En cas de souci

- **Le raccourci ne marche pas** : une autre appli l'utilise peut-être. Willow le signale par une bulle. Change le raccourci dans Réglages → Général.
- **Une appli récemment installée n'est pas trouvée** : quand Willow ne trouve rien, il relit la liste des applis installées (au plus une fois toutes les 10 minutes). Réessaie un peu plus tard, ou relance Willow.
- **Un fichier n'est pas trouvé** : Willow utilise l'index de recherche de Windows, qui couvre surtout tes dossiers perso. Pour chercher ailleurs, ajoute « partout » à ta commande.
- **Signaler un problème** : Réglages → Aide → Signaler. Joins le fichier `willow.log` à l'e-mail.

## Pour le développement

- Tests : `.venv\Scripts\python.exe -m pytest`.
- Les règles du projet sont dans `CLAUDE.md`, et le cahier des charges dans `docs\cahier-des-charges.md`.
