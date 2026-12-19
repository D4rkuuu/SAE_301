import json
import math
import sys

import numpy as np
import pandas as pd

# ===========================================================================
# Référentiels (Dim_Modele, Dim_Horizon, Dim_Culture)
# ===========================================================================
MODELES = {"MRI_AGCM3_2_S": 1, "EC_Earth3P_HR": 2}
HORIZONS = {1: (2020, 2029), 2: (2030, 2039), 3: (2040, 2049)}  # id_horizon -> (annee_debut, annee_fin)

CULTURES = {
    1: {"nom": "Blé tendre (hiver)", "t_base": 0.0,  "gdd_mat": 2150.0, "seuil_gel": -4.0, "eau": 450.0, "stress": 30.0},
    2: {"nom": "Colza (hiver)",      "t_base": 5.0,  "gdd_mat": 2200.0, "seuil_gel": -4.0, "eau": 450.0, "stress": 27.0},
    3: {"nom": "Maïs grain",         "t_base": 6.0,  "gdd_mat": 1600.0, "seuil_gel":  0.0, "eau": 550.0, "stress": 35.0},
    4: {"nom": "Pomme de terre",     "t_base": 7.0,  "gdd_mat": 1500.0, "seuil_gel": -1.0, "eau": 600.0, "stress": 28.0},
    5: {"nom": "Vigne (cuve)",       "t_base": 10.0, "gdd_mat": 1300.0, "seuil_gel": -2.0, "eau": 400.0, "stress": 35.0},
}

# Fenêtre culturale de la campagne N : ((mois, jour, décalage d'année) début, (mois, jour, décalage) fin)
CYCLES = {
    1: ((10, 15, -1), (7, 31, 0)),
    2: ((8, 20, -1), (7, 15, 0)),
    3: ((4, 20, 0), (10, 15, 0)),
    4: ((4, 15, 0), (9, 15, 0)),
    5: ((4, 1, 0), (10, 31, 0)),
}

COLONNES = ["t_min", "t_max", "t_moy", "precip", "et0"]

# Contrôle ET0 : écart toléré entre l'ET0 de l'API et Hargreaves (à valider par l'équipe)
RATIO_ET0_MIN, RATIO_ET0_MAX = 0.7, 1.3


# ===========================================================================
# Évapotranspiration : Hargreaves (FAO-56) — contrôle API et calcul du bilan
# ===========================================================================
def rayonnement_extraterrestre_mm(latitude_deg, jour_annee):
    """Ra en mm/jour équivalent évaporation (FAO-56, éq. 21 ; 1 MJ/m²/j = 0,408 mm/j)."""
    phi = math.radians(latitude_deg)
    dr = 1 + 0.033 * math.cos(2 * math.pi * jour_annee / 365)
    delta = 0.409 * math.sin(2 * math.pi * jour_annee / 365 - 1.39)
    ws = math.acos(max(-1.0, min(1.0, -math.tan(phi) * math.tan(delta))))
    ra_mj = (24 * 60 / math.pi) * 0.0820 * dr * (
        ws * math.sin(phi) * math.sin(delta) + math.cos(phi) * math.cos(delta) * math.sin(ws))
    return 0.408 * ra_mj


def et0_hargreaves(t_min, t_max, t_moy, latitude_deg, jour_annee):
    """ET0 (mm/j) = 0,0023 · Ra · (t_moy + 17,8) · sqrt(t_max − t_min)."""
    ra = rayonnement_extraterrestre_mm(latitude_deg, jour_annee)
    return 0.0023 * ra * (t_moy + 17.8) * math.sqrt(max(t_max - t_min, 0.0))


def ratio_et0(objet):
    """Rapport somme(et0 API) / somme(et0 Hargreaves) sur les jours valides de la série."""
    lat = objet["metadonnees"]["latitude"]
    df = pd.DataFrame(objet["series_meteo"]).dropna(subset=COLONNES)
    df["date"] = pd.to_datetime(df["date"])
    harg = [et0_hargreaves(r.t_min, r.t_max, r.t_moy, lat, r.date.day_of_year) for r in df.itertuples()]
    return float(df["et0"].sum() / max(sum(harg), 1e-9))


# ===========================================================================
# Calcul des indicateurs
# ===========================================================================
def indicateurs_campagne(df, id_culture, annee, latitude_deg):
    """Indicateurs bruts d'une campagne (année N) : GDD, jours de gel, jours de stress, bilan hydrique."""
    cult = CULTURES[id_culture]
    (md, jd, od), (mf, jf, of) = CYCLES[id_culture]
    debut, fin = pd.Timestamp(annee + od, md, jd), pd.Timestamp(annee + of, mf, jf)
    cycle = df[(df["date"] >= debut) & (df["date"] <= fin)].copy()

    # GDD : ((t_min + t_max) / 2) - t_base, jamais négatif ; t_max plafonnée à 30 °C pour le maïs
    tx = np.minimum(cycle["t_max"], 30.0) if id_culture == 3 else cycle["t_max"]
    gdd = float(np.maximum(0.0, (cycle["t_min"] + tx) / 2.0 - cult["t_base"]).sum())

    # Gel critique : avril-mai, t_min <= seuil_gel (seuil inclus)
    printemps = cycle[cycle["date"].dt.month.isin([4, 5])]
    gel = int((printemps["t_min"] <= cult["seuil_gel"]).sum())

    # Stress thermique : juin-août, t_max >= seuil de stress (seuil inclus)
    ete = cycle[cycle["date"].dt.month.isin([6, 7, 8])]
    stress = int((ete["t_max"] >= cult["stress"]).sum())

    # Bilan hydrique : somme(precip - et0_hargreaves) avec Ra fonction de la latitude
    et0_harg = np.array([
        et0_hargreaves(r.t_min, r.t_max, r.t_moy, latitude_deg, int(r.date.day_of_year))
        for r in cycle.itertuples()
    ], dtype=float)
    bilan = float((cycle["precip"].to_numpy(dtype=float) - et0_harg).sum())
    return gdd, gel, stress, bilan


def verdict(gdd, gel, stress, bilan, id_culture):
    c = CULTURES[id_culture]
    if gdd < c["gdd_mat"] or gel >= 5 or stress >= 10 or bilan < -0.5 * c["eau"]:
        return "NON_VIABLE"
    if gel < 1 and stress < 3 and bilan >= -0.25 * c["eau"]:
        return "VIABLE"
    return "A_RISQUE"


def valider_objet(objet):
    """Vérifie un objet d'entrée (§1). Lève ValueError avec un message explicite si le contrat n'est pas respecté."""
    if not isinstance(objet, dict) or "metadonnees" not in objet or "series_meteo" not in objet:
        raise ValueError("objet sans clés 'metadonnees' / 'series_meteo'")
    meta = objet["metadonnees"]
    manquantes = {"code_insee", "id_culture", "id_horizon", "nom_modele", "id_session", "latitude"} - set(meta)
    if manquantes:
        raise ValueError(f"métadonnées manquantes : {sorted(manquantes)}")
    if meta["nom_modele"] not in MODELES:
        raise ValueError(f"nom_modele inconnu : {meta['nom_modele']!r} (attendu : {list(MODELES)})")
    if meta["id_culture"] not in CULTURES:
        raise ValueError(f"id_culture inconnu : {meta['id_culture']!r} (attendu : {list(CULTURES)})")
    if meta["id_horizon"] not in HORIZONS:
        raise ValueError(f"id_horizon inconnu : {meta['id_horizon']!r} (attendu : {list(HORIZONS)})")

    series = objet["series_meteo"]
    if not series:
        raise ValueError("series_meteo vide")
    for col in {"date"} | set(COLONNES):
        if any(col not in jour for jour in series):
            raise ValueError(f"colonne '{col}' manquante dans series_meteo")

    dates = pd.to_datetime(pd.Series([j["date"] for j in series]), errors="coerce")
    if dates.isna().any():
        raise ValueError("dates invalides dans series_meteo (format attendu AAAA-MM-JJ)")
    an_debut, an_fin = HORIZONS[meta["id_horizon"]]
    if dates.duplicated().any():
        raise ValueError("dates en double dans series_meteo")
    if dates.min() != pd.Timestamp(an_debut - 1, 8, 1) or dates.max() != pd.Timestamp(an_fin, 12, 31):
        raise ValueError(
            f"période incohérente avec l'horizon {an_debut}-{an_fin} : attendu du 01/08/{an_debut - 1} "
            f"au 31/12/{an_fin}, reçu du {dates.min():%d/%m/%Y} au {dates.max():%d/%m/%Y}")
    if len(dates) != (dates.max() - dates.min()).days + 1:
        raise ValueError(f"série discontinue : {len(dates)} jours reçus, "
                         f"{(dates.max() - dates.min()).days + 1} attendus")


def calculer_objet(objet, id_fait):
    """Traite un objet d'entrée (1 modèle) -> 1 objet de sortie (§2)."""
    valider_objet(objet)
    meta = objet["metadonnees"]
    id_culture, id_horizon = meta["id_culture"], meta["id_horizon"]
    latitude = float(meta["latitude"])
    an_debut, an_fin = HORIZONS[id_horizon]

    df = pd.DataFrame(objet["series_meteo"])
    df["date"] = pd.to_datetime(df["date"])
    nb_avant = len(df)
    df = df.dropna(subset=COLONNES)  # jours avec valeur manquante ignorés
    if len(df) < nb_avant:
        print(f"  Info [{meta['nom_modele']}] : {nb_avant - len(df)} jour(s) avec valeur manquante ignoré(s).")

    # Calcul année par année, puis moyenne sur les 10 campagnes de l'horizon
    annuels = [indicateurs_campagne(df, id_culture, an, latitude) for an in range(an_debut, an_fin + 1)]
    gdd, gel, stress, bilan = (round(float(np.mean(col)), 1) for col in zip(*annuels))

    return {
        "metadonnees_jointure": {
            "id_fait": id_fait,
            "code_insee": meta["code_insee"],
            "id_culture": id_culture,
            "id_horizon": id_horizon,
            "id_modele": MODELES[meta["nom_modele"]],
            "nom_modele": meta["nom_modele"],
            "id_session": meta["id_session"],
        },
        "indicateurs_calcules": {
            "gdd_cumul_moyen": gdd,
            "nb_jours_gel": gel,
            "nb_jours_stress_th": stress,
            "bilan_hydrique_mm": bilan,
        },
        "verdict": verdict(gdd, gel, stress, bilan, id_culture),
    }


def valider_analyse(objets):
    cles = {(o["metadonnees"]["code_insee"], o["metadonnees"]["id_culture"],
             o["metadonnees"]["id_horizon"], o["metadonnees"]["id_session"]) for o in objets if "metadonnees" in o}
    if len(cles) > 1:
        raise ValueError("les objets d'une même analyse doivent partager code_insee, id_culture, id_horizon et id_session")
    modeles = [o["metadonnees"].get("nom_modele") for o in objets if "metadonnees" in o]
    if len(set(modeles)) != len(modeles):
        raise ValueError(f"modèle présent en double : {modeles}")


def calculer_payload(payload, verbeux=True):
    """Calcule la sortie §2 en mémoire (dict ou liste de dicts) sans écrire de fichier."""
    objets = payload if isinstance(payload, list) else [payload]
    valider_analyse(objets)
    # id_fait : simulé (101, 102...) en l'absence de la vraie clé primaire BDD
    sortie = [calculer_objet(o, 100 + i) for i, o in enumerate(objets, start=1)]
    if verbeux:
        print(f"{len(objets)} objet(s) traité(s) en mémoire.")
    return objets, sortie


def calculer_fichier(chemin_entree, verbeux=True):
    """Lit un fichier d'entrée et retourne (objets, sortie) sans écrire de fichier de sortie."""
    with open(chemin_entree, encoding="utf-8") as f:
        payload = json.load(f)
    return calculer_payload(payload, verbeux=verbeux)


def afficher_controle_et0(objets):
    print("\nContrôle ET0 API / Hargreaves (non bloquant ; bilan calculé avec Hargreaves) :")
    for o in objets:
        r = ratio_et0(o)
        etat = "OK" if RATIO_ET0_MIN <= r <= RATIO_ET0_MAX else "ALERTE : écart important ET0 API vs Hargreaves"
        print(f"  {o['metadonnees']['nom_modele']:<14} ratio = {r:.2f} (toléré {RATIO_ET0_MIN}-{RATIO_ET0_MAX}) -> {etat}")


def main(argv):
    chemin_entree = argv[0] if argv else "series-exemple.json"
    objets, sortie = calculer_fichier(chemin_entree)
    print(json.dumps(sortie, indent=2, ensure_ascii=False))
    afficher_controle_et0(objets)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError, json.JSONDecodeError) as e:
        print(f"ERREUR : {e}", file=sys.stderr)
        sys.exit(1)