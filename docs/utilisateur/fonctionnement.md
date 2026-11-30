# Comprendre le fonctionnement

## Le cycle d'un prêt

```mermaid
flowchart LR
    A["1. Photos avant<br/>État de référence"] --> B["2. Prêt"]
    B --> C["3. Photos après<br/>Restitution"]
    C --> D["4. Analyse IA<br/>Comparaison"]
    D --> E["5. Rapport<br/>et décision humaine"]
    E -. "Analyse complète :<br/>les photos après deviennent<br/>la nouvelle référence" .-> A
```

À chaque analyse, l'application enregistre le rapport **et** les photos
utilisées dans l'historique. Lorsque l'analyse s'est déroulée sans erreur, les
photos après remplacent les photos de référence : elles serviront de photos
avant lors du prochain prêt.

## Les zones photographiées

Les photos sont associées à une zone de l'ordinateur :

| Zone affichée | Vue à photographier |
| --- | --- |
| `dessus` | Capot supérieur |
| `dessous` | Coque inférieure et patins |
| `ecran` | Dalle et bordures de l'écran |
| `clavier` | Touches et pavé tactile |
| `connectique gauche` | Ports situés à gauche |
| `connectique droite` | Ports situés à droite |

Pour chaque zone, l'application affiche une **image d'exemple** qui montre le
cadrage attendu.

!!! info "Règle de comparaison"
    Une comparaison n'est réalisée que lorsqu'une photo **avant** et une photo
    **après** existent pour la même zone.

Pour obtenir des comparaisons fiables, consultez
[Prendre de bonnes photos](bonnes-photos.md).
