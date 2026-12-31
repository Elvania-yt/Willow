# V4 : compte et synchronisation

**En cours.** Étapes 1 à 4 écrites, rien n'est encore essayé en ligne : le propriétaire doit créer le projet Supabase (guide `docs/supabase.md`).

## Décisions

- Critère de fin : sur deux Willow, on se connecte par e-mail ; un réglage ou une routine changé sur l'un apparaît sur l'autre ; déconnexion et suppression du compte effacent bien les données en ligne ; sans compte, aucun envoi ; tous les tests passent.
- Connexion par **code à 6 chiffres** reçu par e-mail (écart au cahier des charges : pas de lien magique, qui devrait revenir du navigateur jusqu'à Willow).
- Supabase appelé en Python pur (`urllib`), **sans nouvelle dépendance**. Jeton de session chiffré par Windows (DPAPI, pywin32), jamais journalisé, l'adresse e-mail non plus.
- Réglage par réglage, le changement le plus récent gagne. Les dossiers interdits et les réglages propres au PC ne partent jamais.
- Historique synchronisé : option décochée par défaut, sans rien de ce qui est dans un dossier interdit. Pas d'envoi des rapports de bug vers Supabase.
- Commande qui contient un texte personnel (`IntentSpec.private`, les rappels) : l'historique ne garde que l'intention, jamais la phrase. L'historique synchronisé (étape 5) ne peut donc pas l'envoyer. Au démarrage, `History.forget_texts` vide celles notées par les versions jusqu'à la 3.1.0.
- Dans Willow, seulement l'adresse du projet et la clé **publique** ; jamais de clé secrète, ni dans le dépôt, ni dans les outils.
- Plan en 6 étapes : 1 projet Supabase · 2 connexion · 3 synchronisation · 4 page Compte et assistant · 5 historique en option · 6 finitions et recette (4.0.0).
- État : étape 1 écrite (`tools/supabase.sql`, `tools/check_supabase.py`, guide `docs/supabase.md`), **pas encore vérifiée en ligne** : le propriétaire doit créer le projet.
- Étapes 2 et 3 écrites, testées sur un faux Supabase seulement (`tests/cloud_fakes.py`), **pas encore essayées en ligne**. `SUPABASE_URL` et `SUPABASE_KEY` (`willow/__init__.py`) sont vides : le compte est éteint tant que l'étape 1 n'est pas vérifiée.
- `core/cloud.py` : `CloudClient` (code, jetons, réglages), redirections refusées, `SessionStore` (`session.bin`, DPAPI). `core/sync.py` : règles, sans réseau, `SyncState` (`sync.json` : dernière valeur commune et heure des changements). `ui/account.py` : `AccountService`, un seul thread réseau, réglages changés seulement dans le thread de l'interface et jamais sous une fenêtre modale.
- Synchronisation : 10 s après le démarrage, à la connexion, 5 s après un changement, puis toutes les 30 min. Raccourcis perso fusionnés un par un. Première connexion : la valeur en ligne gagne, les raccourcis des deux côtés sont gardés, un historique désactivé d'un côté le reste. L'heure du serveur corrige une horloge de PC fausse.
- Étape 4 écrite : page Compte (`ui/panel/account_page.py`), **absente du panneau tant que `SUPABASE_URL` est vide** ; suppression du compte au second clic. Dans l'assistant, « J'ai déjà un compte » enregistre les choix et ouvre cette page. `tests/test_account_page.py` passe le critère de fin par de vrais clics, sur le faux Supabase.
- `conftest.py` interdit `cloud._open` et vide `account.SUPABASE_URL`.
