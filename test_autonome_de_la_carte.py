"""
Script autonome pour tester la génération de la carte agronomique
pour les DEUX modèles climatiques (MRI_AGCM3_2_S et EC_Earth3P_HR)
sans démarrer l'application Flask.

Exemples d'utilisation à la racine du projet :
    python test_carte.py --mode bdd --culture 1 --horizon 3
    python test_carte.py --mode synthese --culture 3 --horizon 3 --indicateur bilan_hydrique_mm
    python test_carte.py --mode cache --culture 1 --horizon 3
    python test_carte.py --mode bdd --modele MRI_AGCM3_2_S
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Assure l'import des modules locaux depuis la racine du projet
RACINE = Path(__file__).resolve().parent
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from controllers.carte_indicateur import (
    _recuperer_faits_carte,
    generer_carte_png,
    synchroniser_cache_open_meteo,
)
from controllers.api_client import MODELES as API_MODELES
from models.indicateurs import CULTURES as REF_CULTURES
from models.indicateurs import HORIZONS as REF_HORIZONS
from models.indicateurs import verdict as calculer_verdict


# Jeu de communes de démonstration (uniquement utilisé avec --mode synthese)
COMMUNES_DEMO = {
    "75056": {"code_insee": "75056", "nom": "Paris", "latitude": 48.8566, "longitude": 2.3522},
    "21231": {"code_insee": "21231", "nom": "Dijon", "latitude": 47.3220, "longitude": 5.0415},
    "69123": {"code_insee": "69123", "nom": "Lyon", "latitude": 45.7640, "longitude": 4.8357},
    "31555": {"code_insee": "31555", "nom": "Toulouse", "latitude": 43.6047, "longitude": 1.4442},
    "33063": {"code_insee": "33063", "nom": "Bordeaux", "latitude": 44.8378, "longitude": -0.5792},
    "59350": {"code_insee": "59350", "nom": "Lille", "latitude": 50.6292, "longitude": 3.0573},
    "35238": {"code_insee": "35238", "nom": "Rennes", "latitude": 48.1173, "longitude": -1.6778},
    "13055": {"code_insee": "13055", "nom": "Marseille", "latitude": 43.2965, "longitude": 5.3698},
}


def generer_faits_synthese(
    communes: dict[str, dict],
    id_culture: int,
    nom_modele: str,
) -> list[dict]:
    """
    Génère des indicateurs réalistes par latitude et par modèle
    pour visualiser deux points de vue distincts (VIABLE / A_RISQUE / NON_VIABLE).
    """
    cult = REF_CULTURES[id_culture]
    # Petit contraste simulé entre les 2 modèles
    offset_stress = 2.0 if nom_modele == "EC_Earth3P_HR" else 0.0
    offset_bilan = -45.0 if nom_modele == "EC_Earth3P_HR" else 0.0

    faits = []
    for code, c in communes.items():
        lat = float(c["latitude"])
        facteur_sud = max(0.0, min(1.0, (50.5 - lat) / 7.5))
        gdd = round(cult["gdd_mat"] * (0.88 + 0.35 * facteur_sud), 1)
        gel = round(max(0.0, 5.5 - 5.5 * facteur_sud), 1)
        stress = round(1.0 + 11.0 * facteur_sud + offset_stress, 1)
        bilan = round(-50.0 - 240.0 * facteur_sud + offset_bilan, 1)
        verd = calculer_verdict(gdd, gel, stress, bilan, id_culture)

        faits.append(
            {
                "code_insee": code,
                "commune_nom": c["nom"],
                "latitude": lat,
                "longitude": float(c["longitude"]),
                "nom_modele": nom_modele,
                "gdd_cumul_moyen": gdd,
                "nb_jours_gel": gel,
                "nb_jours_stress_th": stress,
                "bilan_hydrique_mm": bilan,
                "verdict": verd,
            }
        )
    return faits


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Test autonome de génération de cartes pour les 2 modèles climatiques (Jalon 4)"
    )
    parser.add_argument(
        "--mode",
        choices=["bdd", "synthese", "cache"],
        default="bdd",
        help="bdd = lit Dim_Commune et Fact_Indicateur | synthese = démo hors ligne | cache = api_client",
    )
    parser.add_argument("--culture", type=int, default=1, choices=sorted(REF_CULTURES.keys()))
    parser.add_argument("--horizon", type=int, default=3, choices=sorted(REF_HORIZONS.keys()))
    parser.add_argument(
        "--indicateur",
        default="gdd_cumul_moyen",
        choices=["gdd_cumul_moyen", "nb_jours_gel", "nb_jours_stress_th", "bilan_hydrique_mm"],
    )
    parser.add_argument(
        "--modele",
        default=None,
        choices=API_MODELES,
        help="Si omis, génère UNE carte pour CHACUN des deux modèles.",
    )
    parser.add_argument(
        "--prefixe-sortie",
        default="carte_test",
        help="Préfixe des fichiers PNG générés (ex: carte_test -> carte_test_MRI_AGCM3_2_S.png)",
    )
    args = parser.parse_args()

    modeles_a_generer = [args.modele] if args.modele else list(API_MODELES)

    if args.mode == "synthese":
        communes = COMMUNES_DEMO
        faits_cache = []
    else:
        from models.db import charger_referentiels

        communes, _, _ = charger_referentiels()
        print(f"[{args.mode}] {len(communes)} commune(s) chargée(s) depuis Dim_Commune.")
        if args.mode == "cache":
            faits_cache = []
            for c in communes.values():
                faits_cache.extend(synchroniser_cache_open_meteo(c, args.culture, args.horizon))
        else:
            faits_cache = []

    for nom_modele in modeles_a_generer:
        if args.mode == "synthese":
            faits = generer_faits_synthese(communes, args.culture, nom_modele)
        elif args.mode == "bdd":
            faits = _recuperer_faits_carte(args.culture, args.horizon, nom_modele=nom_modele)
        else:
            faits = [f for f in faits_cache if f["nom_modele"] == nom_modele]

        print(f"  -> [{nom_modele}] {len(faits)} fait(s) utilisé(s).")

        png_bytes = generer_carte_png(
            communes_ref=communes,
            faits=faits,
            id_culture=args.culture,
            id_horizon=args.horizon,
            indicateur=args.indicateur,
            nom_modele=nom_modele,
        )

        nom_fichier = f"{args.prefixe_sortie}_{nom_modele}.png"
        chemin_sortie = RACINE / nom_fichier
        chemin_sortie.write_bytes(png_bytes)
        print(f"  OK -> Carte générée : {chemin_sortie} ({len(png_bytes)} octets)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())