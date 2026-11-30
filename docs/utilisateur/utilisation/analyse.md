# Lancer et lire une analyse

## Lancer l'analyse

Cliquez sur **Lancer l'analyse**. Pour chaque paire de photos avant/après
disponible, l'application :

1. compare la photo avant avec la photo après ;
2. vérifie le résultat avant de l'afficher ;
3. affiche les anomalies détectées dans **Réponse de l'IA** ;
4. encadre en rouge les zones concernées sur les photos après ;
5. enregistre le rapport avec les photos exactes utilisées ;
6. si l'analyse est complète, utilise les photos après comme nouvelles photos
   de référence pour la prochaine restitution.

Le message sous les photos indique le résultat :

| Message | Signification |
| --- | --- |
| **Analyse terminée. Le rapport et les photos comparées sont archivés.** | Toutes les zones ont été analysées ; les photos de référence sont mises à jour. |
| **Analyse partielle : rapport archivé, photos de référence inchangées.** | Au moins une zone est en erreur ; le rapport est conservé, mais les photos avant ne changent pas. |
| **Aucune photo commune à analyser.** | Aucune zone ne possède à la fois une photo avant et une photo après. |

## Lire le rapport

<figure markdown="span">
  ![Résultat d'une analyse](../img/resultat_analyse.png)
  <figcaption>Réponse de l'IA, compteurs, historique et photos utilisées.</figcaption>
</figure>

Le rapport contient une section par zone analysée :

- **Aucune dégradation détectée** si rien n'a été repéré ;
- sinon, pour chaque anomalie : l'**élément** concerné, le type
  d'**anomalie** (rayure, fissure, tâche, choc…), la **gravité** (`aucune`,
  `legere`, `marquee` ou `importante`) et la **BBox**, c'est-à-dire les
  coordonnées du cadre rouge sur la photo.

Sous le rapport, les compteurs indiquent les **jetons** d'entrée et générés,
ainsi que le **temps de génération** et le **temps total** des appels à l'IA.
Pour une analyse de plusieurs zones, ces valeurs sont additionnées. Elles ne
font pas partie du rapport enregistré.

!!! warning "Important"
    Si l'analyse ne peut pas aboutir, un message vous l'indique. Vérifiez que
    les photos sont bien présentes et demandez de l'aide à l'administrateur si
    le problème persiste. Voir aussi la [FAQ](../faq.md).

**Étape suivante :** [Corriger le rapport et consulter l'historique](historique.md)
