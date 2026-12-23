# Willow 3.0.1

Corrige l'installation et la désinstallation de la 3.0.0.

**Corrigé**

- **Raccourci sur le bureau** : la case était grisée, car l'installation démarrait toute seule. Willow attend maintenant que tu cliques sur **Installer**, et tu peux cocher la case avant.
- **Désinstallation** : le dossier de Willow (`%LOCALAPPDATA%\Programs\Willow`) restait sur le disque. Il est maintenant effacé quelques secondes après la fermeture de la fenêtre.
- **« Supprimer aussi mes données »** : effacer tes réglages, tes raccourcis, ton historique et les modèles de voix demande maintenant un second clic, avec un avertissement. Si tu décoches la case, tout est gardé.

**Installer**, dans PowerShell :

```powershell
irm https://github.com/Elvania-yt/Willow/releases/latest/download/install.ps1 | iex
```

Déjà installé ? Réglages → Aide → Rechercher → Installer. [Guide complet](https://github.com/Elvania-yt/Willow/blob/main/docs/installation.md)
