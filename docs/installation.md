# Installer Willow

Willow s'installe pour toi seul, sans droits administrateur, en une minute. Il te faut Windows 10 ou 11 (64 bits) et environ 300 Mo de place libre, plus 440 Mo si tu actives la voix.

## Méthode simple : une ligne à coller

1. Ouvre PowerShell : clic droit sur le bouton Démarrer, puis **Terminal** (ou **Windows PowerShell**).
2. Colle cette ligne, puis appuie sur Entrée :

   ```
   irm https://github.com/Elvania-yt/Willow/releases/latest/download/install.ps1 | iex
   ```

3. Le téléchargement prend une ou deux minutes. Une petite fenêtre « Installation de Willow » s'ouvre, puis Willow se lance tout seul.

Cette ligne télécharge la dernière version de Willow et vérifie que le fichier n'a pas été abîmé ni modifié. Elle l'installe ensuite dans ton dossier `AppData\Local\Programs\Willow`.

## Autre méthode : le fichier zip

1. Télécharge `Willow-<version>-win64.zip` sur la page des versions : `https://github.com/Elvania-yt/Willow/releases`.
2. **Avant de l'ouvrir**, débloque-le : clic droit sur le zip → **Propriétés** → coche **Débloquer** en bas de la fenêtre → **OK**.
   Sans cette étape, la protection de Windows (Contrôle intelligent des applications) peut empêcher Willow de démarrer.
3. Clic droit sur le zip → **Extraire tout…** → **Extraire**.
4. Dans le dossier extrait, double-clique sur **Installer Willow.cmd**.
5. Une fois Willow installé, tu peux supprimer le zip et le dossier extrait.

Si Windows affiche « Windows a protégé votre ordinateur », clique sur **Informations complémentaires**, puis sur **Exécuter quand même**. Willow n'est pas signé (la signature coûte cher), mais il ne lance que le Python officiel, lui-même signé.

## Après l'installation

- Willow est dans le **menu Démarrer**. Pour avoir aussi un raccourci sur le bureau, coche **Créer un raccourci sur le bureau** dans la fenêtre d'installation (case décochée au départ), avant de cliquer sur **Installer**. La désinstallation le retire. Willow vit ensuite dans la zone de notification, près de l'horloge : c'est la petite feuille.
- Au premier lancement, un assistant te demande ta langue, ton raccourci et tes réglages de voix.
- Tes réglages sont dans `AppData\Roaming\Willow`. Une réinstallation ou une mise à jour les garde.

## Mettre à jour

Willow vérifie lui-même, au plus une fois par jour, s'il existe une nouvelle version. Une bulle te prévient alors (« Willow 2.9.1 est disponible »).

1. Clic droit sur la feuille → **Réglages** → **Aide**.
2. Dans la carte **Mises à jour**, clique sur **Installer** (ou d'abord sur **Rechercher**).
3. Willow télécharge la version, vérifie qu'elle est intacte, se ferme puis se relance tout seul. Tes réglages sont gardés.

Si la nouvelle version ne démarre pas, Willow revient tout seul à l'ancienne. Pour ne plus rien demander à GitHub, décoche **Vérifier au démarrage** dans la même carte.

## Désinstaller

Paramètres de Windows → **Applications** → **Applications installées** → **Willow** → **Désinstaller**.

Willow te demande s'il doit aussi supprimer tes données (réglages, historique, rappels, modèles de voix). Par défaut, il les garde. Si tu coches la case, Willow te prévient que tout sera perdu et te demande de cliquer une seconde fois.
