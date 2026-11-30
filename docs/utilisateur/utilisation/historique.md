# Corriger le rapport et consulter l'historique

## Corriger le rapport (validation humaine)

Le rapport de l'IA est enregistré automatiquement dans l'historique dès la fin
de l'[analyse](analyse.md). Pour le corriger :

1. modifiez directement le texte dans **Réponse de l'IA** ;
2. cliquez sur **Enregistrer le rapport**.

Votre version est ajoutée à l'historique avec l'origine `humain` ; le texte
original de l'IA reste conservé. Si vous cliquez sur **Enregistrer le
rapport** sans avoir modifié le texte, le message **Le rapport IA est déjà
sauvegardé dans l'historique** s'affiche et rien n'est dupliqué.

## Consulter l'historique

L'historique des rapports s'affiche sous la réponse de l'IA à l'ouverture de
la page d'analyse et après chaque analyse. Le bouton **Liste des rapports**
l'actualise. Les rapports sont classés du plus récent au plus ancien.

<figure markdown="span">
  ![Historique](../img/historique.png)
  <figcaption>Historique des rapports d'un ordinateur.</figcaption>
</figure>

Chaque rapport indique sa date, son identifiant et son origine :

| Origine | Signification |
| --- | --- |
| `ia` | Texte produit par l'IA, enregistré sans modification |
| `humain` | Texte corrigé par le gestionnaire |

Si des décisions de gestionnaire sont associées à un rapport, elles sont
affichées sous celui-ci avec leur date, le type d'anomalie, la gravité et la
remarque.

## Revoir les photos d'un rapport

Choisissez un rapport dans **Photos d'un rapport précédent** : la galerie
**Photos utilisées pour ce rapport** affiche les photos avant et après
comparées à cette date, y compris les cadres rouges des anomalies.

**Étape suivante :** [Modifier ou supprimer une fiche](modifier-supprimer.md)
