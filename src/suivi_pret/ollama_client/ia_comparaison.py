import json
import asyncio
import math
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, TypedDict, cast

from PIL import Image, ImageDraw

from ..config import get_settings
from ..storage.base import Storage
from .base import OllamaConnectionError, OllamaResponseError
from .vlm import OllamaVLM

# Consigne fixe envoyée en "system" : identique pour toutes les zones.
SYSTEM_PROMPT = (Path(__file__).with_name("prompt.md")).read_text(encoding="utf-8")

# Partie variable envoyée en "prompt" pour chaque zone.
PROMPT_UTILISATEUR = (
    "Zone analysée : {zone}.\n"
    "Image 1 = AVANT le prêt, image 2 = APRÈS restitution.\n"
    "Liste les dégradations nouvelles visibles sur l'image 2."
)
PROMPT_RELANCE = (
    "\n\nTa réponse précédente était invalide ({erreur}). "
    "Réponds de nouveau en respectant strictement le format JSON demandé."
)

# Les bbox sont demandées en coordonnées relatives 0-1000 (format natif de
# Qwen3-VL), puis converties en pixels de l'image après.
ECHELLE_BBOX = 1000
# Les détections dont la confiance est sous ce seuil sont écartées du rapport.
SEUIL_CONFIANCE = 0.5
# Nombre total d'appels au VLM pour une zone si le JSON reçu est invalide.
NB_TENTATIVES = 2

GRAVITES_AUTORISEES = {"legere", "marquee", "importante"}
CHAMPS_ZONE_ATTENDUS = {
    "observation", "element", "anomalie", "gravite", "confiance", "bbox",
}

# Schéma transmis à Ollama (paramètre "format") pour contraindre la sortie.
# L'ordre des propriétés force le modèle à décrire avant de localiser.
SCHEMA_REPONSE: dict[str, Any] = {
    "type": "object",
    "properties": {
        "zones": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "observation": {"type": "string"},
                    "element": {"type": "string"},
                    "anomalie": {"type": "string"},
                    "gravite": {
                        "type": "string",
                        "enum": sorted(GRAVITES_AUTORISEES),
                    },
                    "confiance": {"type": "number", "minimum": 0, "maximum": 1},
                    "bbox": {
                        "type": "array",
                        "items": {
                            "type": "integer",
                            "minimum": 0,
                            "maximum": ECHELLE_BBOX,
                        },
                        "minItems": 4,
                        "maxItems": 4,
                    },
                },
                "required": [
                    "observation", "element", "anomalie",
                    "gravite", "confiance", "bbox",
                ],
            },
        },
    },
    "required": ["zones"],
}

# Température nulle : résultats reproductibles. num_predict borne la durée.
OPTIONS_VLM: dict[str, Any] = {"temperature": 0, "num_predict": 1024}
# Garde le modèle en mémoire entre deux analyses pour éviter son rechargement.
KEEP_ALIVE = "30m"


class ZoneDetection(TypedDict):
    observation: str
    element: str
    anomalie: str
    gravite: str
    confiance: float
    bbox: list[int | float]


class ReponseVLM(TypedDict):
    zones: list[ZoneDetection]


@dataclass(frozen=True, slots=True)
class MetriquesAnalyse:
    """Compteurs agrégés renvoyés par Ollama pour une analyse."""

    jetons_entree: int | None = None
    jetons_generes: int | None = None
    duree_generation_ns: int | None = None
    duree_totale_ns: int | None = None


@dataclass(frozen=True, slots=True)
class ResultatAnalyse:
    """Rapport et métriques associés à une analyse de matériel."""

    rapport: str
    metriques: MetriquesAnalyse


def _refuser_constante_json(valeur: str) -> None:
    raise ValueError(f"constante JSON non standard : {valeur}")


def _est_nombre(valeur: Any) -> bool:
    return (
        not isinstance(valeur, bool)
        and isinstance(valeur, (int, float))
        and math.isfinite(valeur)
    )


def valider_reponse_json(reponse: str) -> ReponseVLM:
    """Parse et valide strictement la réponse JSON produite par le VLM.

    Les bbox sont attendues en coordonnées relatives (0 à ECHELLE_BBOX).
    """
    try:
        donnees = json.loads(reponse, parse_constant=_refuser_constante_json)
    except (json.JSONDecodeError, ValueError) as exc:
        raise ValueError("JSON syntaxiquement invalide") from exc

    if not isinstance(donnees, dict) or set(donnees) != {"zones"}:
        raise ValueError("la racine doit être un objet contenant uniquement 'zones'")
    if not isinstance(donnees["zones"], list):
        raise ValueError("'zones' doit être une liste")

    for index, zone in enumerate(donnees["zones"]):
        if not isinstance(zone, dict) or set(zone) != CHAMPS_ZONE_ATTENDUS:
            raise ValueError(
                f"la zone {index} doit contenir exactement : observation, "
                "element, anomalie, gravite, confiance et bbox"
            )
        if not all(
            isinstance(zone[champ], str)
            for champ in ("observation", "element", "anomalie")
        ):
            raise ValueError(f"les champs texte de la zone {index} sont invalides")
        if zone["gravite"] not in GRAVITES_AUTORISEES:
            raise ValueError(f"gravité inconnue pour la zone {index}")
        if not _est_nombre(zone["confiance"]) or not 0 <= zone["confiance"] <= 1:
            raise ValueError(f"la confiance de la zone {index} doit être entre 0 et 1")

        bbox = zone["bbox"]
        if (
            not isinstance(bbox, list)
            or len(bbox) != 4
            or not all(_est_nombre(coord) for coord in bbox)
            or any(coord < 0 or coord > ECHELLE_BBOX for coord in bbox)
            or bbox[0] > bbox[2]
            or bbox[1] > bbox[3]
        ):
            raise ValueError(
                f"la bbox de la zone {index} doit contenir quatre coordonnées "
                f"valides entre 0 et {ECHELLE_BBOX}"
            )

    return cast(ReponseVLM, donnees)


def convertir_bbox(
    bbox: list[int | float], largeur_image: int, hauteur_image: int,
) -> list[int]:
    """Convertit une bbox relative (0-ECHELLE_BBOX) en pixels de l'image."""
    x_min, y_min, x_max, y_max = bbox
    return [
        round(x_min * largeur_image / ECHELLE_BBOX),
        round(y_min * hauteur_image / ECHELLE_BBOX),
        round(x_max * largeur_image / ECHELLE_BBOX),
        round(y_max * hauteur_image / ECHELLE_BBOX),
    ]


def construire_categories(
    photos: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Associe les photos avant/après par zone, sans accès au stockage."""
    photos_avant = {p["type_photo"]: p for p in photos if p["est_avant"]}
    photos_apres = {p["type_photo"]: p for p in photos if not p["est_avant"]}

    categories = []
    for zone in sorted(photos_avant.keys() & photos_apres.keys()):
        categories.append(
            {
                "zone": zone,
                "before": photos_avant[zone],
                "after": photos_apres[zone],
            }
        )
    return categories


async def analyser_categorie(
    client: OllamaVLM,
    categorie: dict[str, Any],
    model: str,
    *,
    storage: Storage,
) -> dict:
    """Appelle le VLM pour une seule catégorie (2 images) et retourne le JSON parsé."""
    zone = categorie["zone"]
    before_photo = categorie["before"]
    after_photo = categorie["after"]

    print(f" Analyse de la zone : {zone}...")
    with Image.open(BytesIO(after_photo["image_data"])) as image:
        largeur_image, hauteur_image = image.size

    prompt = PROMPT_UTILISATEUR.format(zone=zone)
    resultats = []
    erreur_json: ValueError | None = None
    parsed: ReponseVLM | None = None
    for _ in range(NB_TENTATIVES):
        try:
            result = await client.compare_images(
                model=model,
                prompt=prompt,
                system=SYSTEM_PROMPT,
                image_before=before_photo["image_data"],
                image_after=after_photo["image_data"],
                format=SCHEMA_REPONSE,
                options=OPTIONS_VLM,
                keep_alive=KEEP_ALIVE,
            )
        except (OllamaConnectionError, OllamaResponseError) as exc:
            print(f"  Erreur pour la zone '{zone}' : {exc}")
            return {"zone": zone, "error": str(exc), "zones": []}

        resultats.append(result)
        try:
            parsed = valider_reponse_json(result.response)
            break
        except ValueError as exc:
            print(f"  JSON invalide pour la zone '{zone}' : {result.response!r}")
            erreur_json = exc
            # Relance avec la raison du rejet pour que le modèle se corrige.
            prompt = PROMPT_UTILISATEUR.format(zone=zone) + PROMPT_RELANCE.format(
                erreur=exc,
            )

    def sommer(attribut: str) -> int | None:
        valeurs = [
            valeur
            for resultat in resultats
            if isinstance((valeur := getattr(resultat, attribut, None)), int)
        ]
        return sum(valeurs) if valeurs else None

    metriques = {
        "jetons_entree": sommer("prompt_eval_count"),
        "jetons_generes": sommer("eval_count"),
        "duree_generation_ns": sommer("eval_duration"),
        "duree_totale_ns": sommer("total_duration"),
    }

    if parsed is None:
        return {
            "zone": zone,
            "zone_analysee": zone,
            "error": str(erreur_json),
            "zones": [],
            "metriques": metriques,
        }

    zones_retenues = []
    for detection in parsed["zones"]:
        if detection["confiance"] < SEUIL_CONFIANCE:
            continue
        detection["bbox"] = convertir_bbox(
            detection["bbox"], largeur_image, hauteur_image,
        )
        zones_retenues.append(detection)

    parsed["zones"] = zones_retenues
    parsed["zone_analysee"] = zone
    parsed["metriques"] = metriques
    if zones_retenues:
        image_annotee = affichage_defaut(
            after_photo["image_data"],
            zones_retenues,
        )
        await asyncio.to_thread(
            storage.enregistrer_image_annotee,
            after_photo["id_photo"],
            image_annotee,
        )
        parsed["image_annotee"] = "enregistrée en base"
    return parsed

def conversion_texte(categorie: dict) -> str:
    """
    convertie le json en texte pour l'interface ce qui est le travail demandé.
    """
    zone = categorie.get("zone_analysee", categorie.get("zone", "inconnue"))

    if "error" in categorie:
        return f"Zone {zone} : Erreur - {categorie.get('error', 'inconnue')}"

    zones = categorie.get("zones", [])
    if "raw_response" in categorie and categorie["raw_response"]:
        return f"Zone {zone} : {categorie['raw_response']}"

    if not zones:
        return f"Zone {zone} : Aucune dégradation détectée."

    texte = f"Zone {zone} :\n"
    for z in zones:
        texte += (
            f"- Élément : {z.get('element', 'inconnu')}, "
            f"Anomalie : {z.get('anomalie', 'inconnue')}, "
            f"Gravité : {z.get('gravite', 'inconnue')}, "
            f"Confiance : {z.get('confiance', 'inconnue')}, "
            f"BBox : {z.get('bbox', [])}\n"
        )
    return texte.strip()


async def analyser_materiel(
    materiel_id: int,
    type_photo: str | None = None,
    *,
    storage: Storage,
    photos_comparaison: list[dict[str, Any]] | None = None,
) -> ResultatAnalyse:
    """Analyse les photos d'un matériel et retourne le rapport affichable."""
    settings = get_settings()
    if photos_comparaison is None:
        # Le stockage ouvre et ferme sa connexion dans le thread de travail.
        photos_comparaison = await asyncio.to_thread(
            storage.recuperer_photos_comparaison, materiel_id, type_photo,
        )
    elif type_photo is not None:
        photos_comparaison = [
            photo for photo in photos_comparaison
            if photo["type_photo"] == type_photo
        ]
    categories = construire_categories(photos_comparaison)
    if not categories:
        return ResultatAnalyse(
            "Aucune photo commune trouvée pour ce matériel.",
            MetriquesAnalyse(),
        )

    rapports = []
    async with OllamaVLM(
        base_url=settings.OLLAMA_HOST,
    ) as client:
        for categorie in categories:
            rapports.append(
                await analyser_categorie(
                    client,
                    categorie,
                    model=settings.OLLAMA_VLM_MODEL,
                    storage=storage,
                )
            )
    resultats = [conversion_texte(rapport) for rapport in rapports]
    metriques = [
        rapport["metriques"]
        for rapport in rapports
        if "metriques" in rapport
    ]

    def sommer(cle: str) -> int | None:
        valeurs = [
            valeur
            for metrique in metriques
            if isinstance((valeur := metrique[cle]), int)
        ]
        return sum(valeurs) if valeurs else None

    return ResultatAnalyse(
        rapport="\n\n".join(resultats),
        metriques=MetriquesAnalyse(
            jetons_entree=sommer("jetons_entree"),
            jetons_generes=sommer("jetons_generes"),
            duree_generation_ns=sommer("duree_generation_ns"),
            duree_totale_ns=sommer("duree_totale_ns"),
        ),
    )

def affichage_defaut(image_data: bytes, zones: list[dict[str, Any]],)-> bytes:
    """Dessine les BBoxes des défauts avec une couleur distincte."""
    with Image.open(BytesIO(image_data)) as image:
        image_annotee = image.convert("RGB")

    dessin = ImageDraw.Draw(image_annotee)
    largeur, hauteur = image_annotee.size
    for zone in zones:
        bbox = zone.get("bbox")
        if not isinstance(bbox, list) or len(bbox) != 4:
            continue
        if any(
            isinstance(coord, bool)
            or not isinstance(coord, (int, float))
            or not math.isfinite(coord)
            for coord in bbox
        ):
            continue

        x_min, y_min, x_max, y_max = bbox
        x_min = max(0, min(x_min, largeur))
        y_min = max(0, min(y_min, hauteur))
        x_max = max(0, min(x_max, largeur))
        y_max = max(0, min(y_max, hauteur))
        if x_min <= x_max and y_min <= y_max:
            dessin.rectangle(
                (x_min, y_min, x_max, y_max),
                outline=(255, 0, 0),
                width=4,
            )

    image_sortie = BytesIO()
    image_annotee.save(image_sortie, format="PNG")
    return image_sortie.getvalue()
