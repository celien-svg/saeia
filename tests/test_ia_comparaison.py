"""Tests de validation stricte des reponses JSON du VLM."""

import json
from io import BytesIO
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch
from PIL import Image

from src.suivi_pret.ollama_client.ia_comparaison import (
    ECHELLE_BBOX,
    GRAVITES_AUTORISEES,
    NB_TENTATIVES,
    PROMPT_UTILISATEUR,
    SCHEMA_REPONSE,
    SEUIL_CONFIANCE,
    SYSTEM_PROMPT,
    analyser_categorie,
    analyser_materiel,
    convertir_bbox,
    valider_reponse_json,
)


def image_png(largeur: int = 600, hauteur: int = 600) -> bytes:
    image = BytesIO()
    Image.new("RGB", (largeur, hauteur), "white").save(image, format="PNG")
    return image.getvalue()


def zone_valide(**champs) -> dict:
    zone = {
        "observation": "rayure fine absente de l'image avant",
        "element": "ecran",
        "anomalie": "rayure",
        "gravite": "legere",
        "confiance": 0.9,
        "bbox": [100, 200, 300, 400],
    }
    zone.update(champs)
    return zone


def reponse_vlm(texte: str, **metriques) -> SimpleNamespace:
    valeurs = {
        "prompt_eval_count": None,
        "eval_count": None,
        "eval_duration": None,
        "total_duration": None,
    }
    valeurs.update(metriques)
    return SimpleNamespace(response=texte, **valeurs)


class PromptTest(TestCase):
    def test_prompt_systeme_decrit_le_format_attendu(self) -> None:
        self.assertIn('exactement : {"zones": []}', SYSTEM_PROMPT)
        self.assertIn("0 à 1000", SYSTEM_PROMPT)
        for champ in ("observation", "confiance", "bbox"):
            self.assertIn(f'"{champ}"', SYSTEM_PROMPT)
        for gravite in GRAVITES_AUTORISEES:
            self.assertIn(gravite, SYSTEM_PROMPT)

    def test_prompt_utilisateur_contient_la_zone(self) -> None:
        self.assertIn("ecran", PROMPT_UTILISATEUR.format(zone="ecran"))

    def test_schema_coherent_avec_le_validateur(self) -> None:
        items = SCHEMA_REPONSE["properties"]["zones"]["items"]
        self.assertEqual(set(items["required"]), set(zone_valide()))
        self.assertEqual(set(items["properties"]["gravite"]["enum"]), GRAVITES_AUTORISEES)
        self.assertEqual(items["properties"]["bbox"]["items"]["maximum"], ECHELLE_BBOX)


class ValidationJsonTest(TestCase):
    def test_accepte_une_reponse_valide(self) -> None:
        resultat = valider_reponse_json(json.dumps({"zones": [zone_valide()]}))

        self.assertEqual(resultat["zones"][0]["gravite"], "legere")
        self.assertEqual(resultat["zones"][0]["bbox"], [100, 200, 300, 400])

    def test_accepte_une_reponse_vide(self) -> None:
        self.assertEqual(valider_reponse_json('{"zones": []}'), {"zones": []})

    def test_refuse_un_json_syntaxiquement_invalide(self) -> None:
        with self.assertRaisesRegex(ValueError, "syntaxiquement invalide"):
            valider_reponse_json('{"zones": [}')

    def test_refuse_une_racine_qui_n_est_pas_un_objet(self) -> None:
        with self.assertRaises(ValueError):
            valider_reponse_json("[]")

    def test_refuse_une_racine_avec_zones_non_liste(self) -> None:
        with self.assertRaises(ValueError):
            valider_reponse_json('{"zones": {}}')

    def test_refuse_une_zone_incomplete(self) -> None:
        zone = zone_valide()
        del zone["observation"]
        with self.assertRaises(ValueError):
            valider_reponse_json(json.dumps({"zones": [zone]}))

    def test_refuse_une_gravite_inconnue(self) -> None:
        for gravite in ("critique", "aucune"):
            with self.subTest(gravite=gravite):
                with self.assertRaisesRegex(ValueError, "gravité inconnue"):
                    valider_reponse_json(
                        json.dumps({"zones": [zone_valide(gravite=gravite)]})
                    )

    def test_refuse_une_confiance_invalide(self) -> None:
        for confiance in (1.5, -0.1, "haute", True):
            with self.subTest(confiance=confiance):
                with self.assertRaisesRegex(ValueError, "confiance"):
                    valider_reponse_json(
                        json.dumps({"zones": [zone_valide(confiance=confiance)]})
                    )

    def test_refuse_une_bbox_qui_n_a_pas_quatre_coordonnees(self) -> None:
        with self.assertRaises(ValueError):
            valider_reponse_json(json.dumps({"zones": [zone_valide(bbox=[0, 0, 10])]}))

    def test_refuse_une_bbox_incoherente(self) -> None:
        with self.assertRaises(ValueError):
            valider_reponse_json(json.dumps({"zones": [zone_valide(bbox=[10, 0, 1, 10])]}))

    def test_refuse_une_bbox_au_dela_de_l_echelle(self) -> None:
        with self.assertRaises(ValueError):
            valider_reponse_json(
                json.dumps({"zones": [zone_valide(bbox=[0, 0, ECHELLE_BBOX + 1, 400])]})
            )


class ConversionBboxTest(TestCase):
    def test_convertit_les_coordonnees_relatives_en_pixels(self) -> None:
        self.assertEqual(
            convertir_bbox([0, 250, 500, 1000], largeur_image=600, hauteur_image=400),
            [0, 100, 300, 400],
        )


class AnalyseCategorieTest(IsolatedAsyncioTestCase):
    def categorie(self, largeur: int = 600, hauteur: int = 600) -> dict:
        return {
            "zone": "ecran",
            "before": {"image_data": b"avant"},
            "after": {"image_data": image_png(largeur, hauteur), "id_photo": 1},
        }

    async def test_analyser_materiel_agrege_les_metriques_des_zones(self) -> None:
        client = Mock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=None)
        client.compare_images = AsyncMock(side_effect=[
            reponse_vlm(
                '{"zones": []}',
                prompt_eval_count=100,
                eval_count=10,
                eval_duration=2_000_000_000,
                total_duration=3_000_000_000,
            ),
            reponse_vlm(
                '{"zones": []}',
                prompt_eval_count=200,
                eval_count=20,
                eval_duration=4_000_000_000,
                total_duration=5_000_000_000,
            ),
        ])
        photos = []
        for type_photo in ("ecran", "clavier"):
            photos.extend([
                {
                    "type_photo": type_photo,
                    "est_avant": True,
                    "image_data": image_png(),
                },
                {
                    "type_photo": type_photo,
                    "est_avant": False,
                    "image_data": image_png(),
                    "id_photo": type_photo,
                },
            ])

        with (
            patch(
                "src.suivi_pret.ollama_client.ia_comparaison.get_settings",
                return_value=SimpleNamespace(
                    OLLAMA_HOST="http://ollama.test",
                    OLLAMA_VLM_MODEL="test-model",
                ),
            ),
            patch(
                "src.suivi_pret.ollama_client.ia_comparaison.OllamaVLM",
                return_value=client,
            ),
        ):
            resultat = await analyser_materiel(1, storage=Mock(), photos_comparaison=photos)

        self.assertEqual(resultat.metriques.jetons_entree, 300)
        self.assertEqual(resultat.metriques.jetons_generes, 30)
        self.assertEqual(resultat.metriques.duree_generation_ns, 6_000_000_000)
        self.assertEqual(resultat.metriques.duree_totale_ns, 8_000_000_000)

    async def test_envoie_system_schema_et_options(self) -> None:
        client = Mock()
        client.compare_images = AsyncMock(return_value=reponse_vlm('{"zones": []}'))

        await analyser_categorie(
            client, self.categorie(), model="test-model", storage=Mock(),
        )

        kwargs = client.compare_images.await_args.kwargs
        self.assertEqual(kwargs["system"], SYSTEM_PROMPT)
        self.assertEqual(kwargs["format"], SCHEMA_REPONSE)
        self.assertEqual(kwargs["options"]["temperature"], 0)
        self.assertIn("ecran", kwargs["prompt"])

    async def test_relance_une_fois_puis_retourne_une_erreur_controlee(self) -> None:
        client = Mock()
        client.compare_images = AsyncMock(return_value=reponse_vlm("[]", eval_count=5))

        resultat = await analyser_categorie(
            client, self.categorie(), model="test-model", storage=Mock(),
        )

        self.assertEqual(client.compare_images.await_count, NB_TENTATIVES)
        relance = client.compare_images.await_args_list[-1].kwargs["prompt"]
        self.assertIn("invalide", relance)
        self.assertEqual(resultat["zone_analysee"], "ecran")
        self.assertEqual(resultat["zones"], [])
        self.assertIn("racine", resultat["error"])
        self.assertEqual(resultat["metriques"]["jetons_generes"], 5 * NB_TENTATIVES)

    async def test_relance_reussie_apres_un_json_invalide(self) -> None:
        client = Mock()
        client.compare_images = AsyncMock(side_effect=[
            reponse_vlm("pas du json"),
            reponse_vlm('{"zones": []}'),
        ])

        resultat = await analyser_categorie(
            client, self.categorie(), model="test-model", storage=Mock(),
        )

        self.assertNotIn("error", resultat)
        self.assertEqual(resultat["zones"], [])

    async def test_bbox_hors_echelle_retourne_une_erreur_sans_annotation(self) -> None:
        client = Mock()
        client.compare_images = AsyncMock(return_value=reponse_vlm(json.dumps({
            "zones": [zone_valide(bbox=[10, 10, 1001, 100])],
        })))
        storage = Mock()

        resultat = await analyser_categorie(
            client, self.categorie(), model="test-model", storage=storage,
        )

        self.assertIn("error", resultat)
        self.assertEqual(resultat["zones"], [])
        storage.enregistrer_image_annotee.assert_not_called()

    async def test_filtre_les_detections_peu_confiantes_et_convertit_en_pixels(self) -> None:
        client = Mock()
        client.compare_images = AsyncMock(return_value=reponse_vlm(json.dumps({
            "zones": [
                zone_valide(confiance=SEUIL_CONFIANCE - 0.1),
                zone_valide(confiance=0.8, bbox=[0, 500, 500, 1000]),
            ],
        })))
        storage = Mock()

        resultat = await analyser_categorie(
            client, self.categorie(600, 400), model="test-model", storage=storage,
        )

        self.assertEqual(len(resultat["zones"]), 1)
        self.assertEqual(resultat["zones"][0]["bbox"], [0, 200, 300, 400])
        storage.enregistrer_image_annotee.assert_called_once()

    async def test_aucune_annotation_si_tout_est_filtre(self) -> None:
        client = Mock()
        client.compare_images = AsyncMock(return_value=reponse_vlm(json.dumps({
            "zones": [zone_valide(confiance=0.1)],
        })))
        storage = Mock()

        resultat = await analyser_categorie(
            client, self.categorie(), model="test-model", storage=storage,
        )

        self.assertEqual(resultat["zones"], [])
        storage.enregistrer_image_annotee.assert_not_called()


if __name__ == "__main__":
    import unittest

    unittest.main()
