# Préparer la base en ligne (V4)

À faire une seule fois, par le créateur de Willow. Les proches n'ont rien à faire ici.

## 1. Créer le projet

1. Crée un compte sur <https://supabase.com>, puis **New project** (offre gratuite).
2. Nom : `willow`. Région : en Europe. Le mot de passe de la base ne sert pas à Willow : garde-le pour toi.

## 2. Créer la table

**SQL Editor** → **New query** → colle tout le contenu de `tools/supabase.sql` → **Run**.

## 3. Brancher l'envoi des e-mails

L'envoi fourni par Supabase n'écrit qu'aux membres de ton équipe, 2 e-mails par heure au plus. Il faut donc un service SMTP. Avec Gmail :

1. Active la validation en deux étapes sur le compte Google, puis crée un **mot de passe d'application** : <https://myaccount.google.com/apppasswords>.
2. Dans Supabase, section **Authentication**, ouvre les réglages **SMTP** et active le SMTP personnalisé :
   - expéditeur : ton adresse Gmail, nom `Willow` ;
   - serveur `smtp.gmail.com`, port `587` ;
   - utilisateur : ton adresse Gmail ; mot de passe : le mot de passe d'application.

Ce mot de passe va dans Supabase et nulle part ailleurs. Les proches verront ton adresse comme expéditeur.

## 4. Envoyer un code au lieu d'un lien

1. **Authentication** → modèles d'e-mails (**Email Templates**). Dans **Confirm sign up** *et* **Magic link**, remplace le contenu par :

   ```html
   <h2>Willow</h2>
   <p>Ton code de connexion / Your sign-in code:</p>
   <p style="font-size:24px"><b>{{ .Token }}</b></p>
   ```

2. Dans les réglages de la connexion par e-mail (**Email**), mets la longueur du code à **6**.

## 5. Vérifier

L'adresse du projet et la clé publique (`sb_publishable_…`) sont dans les réglages du projet, **API Keys**. La clé publique est faite pour être dans l'application. La clé **secrète** (`sb_secret_…`) ne doit jamais sortir de Supabase.

```powershell
.venv\Scripts\python.exe tools\check_supabase.py --url https://xxxx.supabase.co --key sb_publishable_... --email ton-adresse@gmail.com
```

Tu reçois deux codes (comptes d'essai `+willow1` et `+willow2`), à taper dans PowerShell. Le script vérifie qu'un compte ne peut pas lire ni modifier les données de l'autre, puis supprime les deux comptes d'essai.

## À savoir

Un projet gratuit presque inactif pendant une semaine est mis en pause (Supabase prévient par e-mail). Il se relance depuis le site. En attendant, Willow marche normalement, sans synchronisation.
