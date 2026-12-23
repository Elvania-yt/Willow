# Willow 3.0.2

Corrige la fenêtre de désinstallation.

**Corrigé**

- **Désinstaller** : les boutons **Fermer** et la croix de la fenêtre de désinstallation ne répondaient pas, et le dossier de Willow (`%LOCALAPPDATA%\Programs\Willow`) restait donc sur le disque. La fenêtre se ferme maintenant normalement, et le dossier est effacé quelques secondes après.

**Rappel de la 3.0.1**

- La case **Créer un raccourci sur le bureau** se coche avant de cliquer sur **Installer**.
- **Supprimer aussi mes données** demande un second clic, avec un avertissement.

**Installer**, dans PowerShell :

```powershell
irm https://github.com/Elvania-yt/Willow/releases/latest/download/install.ps1 | iex
```

Déjà installé ? Réglages → Aide → Rechercher → Installer. [Guide complet](https://github.com/Elvania-yt/Willow/blob/main/docs/installation.md)
