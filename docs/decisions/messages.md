# Messages (issue #1)

**État : écrit, testé sur un faux Signal seulement.** Aucun message n'a encore été envoyé en vrai. À essayer par le propriétaire avant de publier.

## Décisions

- Signal d'abord, et seul pour l'instant. Discord montre ses contrôles aussi, mais ouvrir la bonne conversation reste à étudier. WhatsApp n'a pas pu être essayé.
- La confirmation vient **avant** d'ouvrir Signal (écart à l'issue, qui la plaçait après) : Signal passe devant, la barre se ferme, et une question posée à ce moment serait perdue.
- Après le « oui », rien ne part tant que tout n'est pas vérifié : nom de la conversation identique à celui du contact, champ vide au départ, texte relu identique, conversation revérifiée, un seul bouton d'envoi. Sinon, Willow retire son texte et le dit. Un brouillon déjà présent n'est jamais touché.
- Le nom affiché par Signal peut différer de celui qu'on dit (« Léa » / « Léa Martin ») : champ facultatif du contact, comparé en entier.
- Contacts (`contacts.items`) **jamais synchronisés** : ce sont les données d'autres personnes.
- `messages.send` est `private` (jamais dans l'historique) et `free_text` (texte repris tel quel, « puis » compris).

## Repères dans Signal

- Relevés dans le code de Signal Desktop 8.39.3 (`resources/app.asar`) : titre `module-ConversationHeader__header--clickable`, champ `ql-editor`, bouton « Envoyer un message » / « Send Message » (visible seulement quand il y a du texte). Une mise à jour de Signal peut les changer : la commande s'arrête alors sans rien envoyer.
- Lien `sgnl://signal.me/#p/<numéro>` pour ouvrir la conversation.

## Pièges

- **Écran éteint** : Signal ne se redessine plus, et ce que Willow lit n'est plus à jour. Constaté le 31/12/2026 : le texte écrit n'est relu qu'à l'action suivante. Willow n'envoie alors rien. Même risque pour « clique sur… » et pour les jeux.
- La valeur d'un champ ne se lit pas aussitôt écrite : toujours attendre et relire.
