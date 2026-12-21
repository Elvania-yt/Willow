# Installer Willow

Willow s'installe pour toi seul, sans droits administrateur, en une minute. Il te faut Windows 10 ou 11 (64 bits) et environ 300 Mo de place libre, plus 440 Mo si tu actives la voix.

> L'adresse du dépôt (`<dépôt>` ci-dessous) sera complétée à la première publication.

## Méthode simple : une ligne à coller

1. Ouvre PowerShell : clic droit sur le bouton Démarrer, puis **Terminal** (ou **Windows PowerShell**).
2. Colle cette ligne, puis appuie sur Entrée :

   ```
   irm https://github.com/<dépôt>/releases/latest/download/install.ps1 | iex
   ```

3. Le téléchargement prend une ou deux minutes. Une petite fenêtre « Installation de Willow » s'ouvre, puis Willow se lance tout seul.

Cette ligne télécharge la dernière version de Willow et vérifie que le fichier n'a pas été abîmé ni modifié. Elle l'installe ensuite dans ton dossier `AppData\Local\Programs\Willow`.

## Autre méthode : le fichier zip

1. Télécharge `Willow-<version>-win64.zip` sur la page des versions : `https://github.com/<dépôt>/releases`.
2. **Avant de l'ouvrir**, débloque-le : clic droit sur le zip → **Propriétés** → coche **Débloquer** en bas de la fenêtre → **OK**.
   Sans cette étape, la protection de Windows (Contrôle intelligent des applications) peut empêcher Willow de démarrer.
3. Clic droit sur le zip → **Extraire tout…** → **Extraire**.
4. Dans le dossier extrait, double-clique sur **Installer Willow.cmd**.
5. Une fois Willow installé, tu peux supprimer le zip et le dossier extrait.

Si Windows affiche « Windows a protégé votre ordinateur », clique sur **Informations complémentaires**, puis sur **Exécuter quand même**. Willow n'est pas signé (la signature coûte cher), mais il ne lance que le Python officiel, lui-même signé.

## Après l'installation

- Willow est dans le **menu Démarrer**. Il vit ensuite dans la zone de notification, près de l'horloge : c'est la petite feuille.
- Au premier lancement, un assistant te demande ta langue, ton raccourci et tes réglages de voix.
- Tes réglages sont dans `AppData\Roaming\Willow`. Une réinstallation ou une mise à jour les garde.

## Désinstaller

Paramètres de Windows → **Applications** → **Applications installées** → **Willow** → **Désinstaller**.

Willow te demande s'il doit aussi supprimer tes données (réglages, historique, rappels, modèles de voix). Par défaut, il les garde.
