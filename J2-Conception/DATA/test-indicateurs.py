import copy
import json
import math
import os
import sys
import tempfile
from datetime import date, timedelta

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
    harg = [et0_hargreaves(r.t_min, r.t_max, r.t_moy, lat, r.date.dayofyear) for r in df.itertuples()]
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
        et0_hargreaves(r.t_min, r.t_max, r.t_moy, latitude_deg, int(r.date.dayofyear))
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


def calculer_fichier(chemin_entree, chemin_sortie, verbeux=True):
    with open(chemin_entree, encoding="utf-8") as f:
        payload = json.load(f)
    objets = payload if isinstance(payload, list) else [payload]
    valider_analyse(objets)
    # id_fait : simulé (101, 102...) en l'absence de la vraie clé primaire BDD
    sortie = [calculer_objet(o, 100 + i) for i, o in enumerate(objets, start=1)]
    with open(chemin_sortie, "w", encoding="utf-8") as f:
        json.dump(sortie, f, indent=2, ensure_ascii=False)
    if verbeux:
        print(f"{len(objets)} objet(s) lu(s) dans '{chemin_entree}' -> '{chemin_sortie}' écrit.")
    return objets, sortie


def afficher_controle_et0(objets):
    print("\nContrôle ET0 API / Hargreaves (non bloquant ; bilan calculé avec Hargreaves) :")
    for o in objets:
        r = ratio_et0(o)
        etat = "OK" if RATIO_ET0_MIN <= r <= RATIO_ET0_MAX else "ALERTE : écart important ET0 API vs Hargreaves"
        print(f"  {o['metadonnees']['nom_modele']:<14} ratio = {r:.2f} (toléré {RATIO_ET0_MIN}-{RATIO_ET0_MAX}) -> {etat}")


# ===========================================================================
# Jeu de test à résultats connus par construction (série synthétique)
# ===========================================================================
def generer_objet_synthetique(nom_modele, nb_gel, nb_canicule):
    """
    Objet §1 déterministe (Dijon, horizon 2040-2049, 3 806 jours). Chaque année :
      - nb_gel jours de gelée à −4,5 °C à partir du 10 avril,
      - nb_canicule jours à 36 °C (t_max) à partir du 20 juillet.
    Hors événements : t_moy sinusoïdale (11 ± 10 °C), t_min = t_moy − 4, t_max = t_moy + 4
    (jamais de gel ni de stress), et0 sinusoïdale, 8 mm de pluie un jour sur quatre.
    """
    dates = pd.date_range("2039-08-01", "2049-12-31", freq="D")
    jours = dates.day_of_year.values
    t_moy = np.round(11.0 + 10.0 * np.sin(2 * np.pi * (jours - 105) / 365.0), 1)
    df = pd.DataFrame({
        "date": dates,
        "t_min": np.round(t_moy - 4.0, 1),
        "t_max": np.round(t_moy + 4.0, 1),
        "t_moy": t_moy,
        "precip": np.where(np.arange(len(dates)) % 4 == 0, 8.0, 0.0),
        "et0": np.round(2.5 + 1.8 * np.sin(2 * np.pi * (jours - 105) / 365.0), 2),
    })
    m, j = df["date"].dt.month, df["date"].dt.day
    gel = m.eq(4) & j.between(10, 10 + nb_gel - 1)
    canicule = m.eq(7) & j.between(20, 20 + nb_canicule - 1)
    df.loc[gel, ["t_min", "t_moy"]] = [-4.5, 2.0]
    df.loc[canicule, ["t_max", "t_moy"]] = [36.0, 28.0]
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    return {
        "metadonnees": {
            "code_insee": "21231", "nom_commune": "Dijon", "latitude": 47.32, "longitude": 5.04,
            "id_culture": 1, "id_horizon": 3, "horizon": "2040-2049",
            "nom_modele": nom_modele, "id_session": "synthetique-0001",
        },
        "series_meteo": df.astype(object).to_dict(orient="records"),
    }


def generer_serie_synthetique():
    """Modèle 1 : 3 gelées + 4 jours de canicule par an ; modèle 2 : 2 gelées + 5 jours de canicule par an."""
    return [generer_objet_synthetique("MRI_AGCM3_2_S", 3, 4),
            generer_objet_synthetique("EC_Earth3P_HR", 2, 5)]


# Résultats attendus PAR CONSTRUCTION (nb moyen de jours par an) : {id_culture: (gel, stress)}
ATTENDU_CONSTRUCTION = {
    "MRI_AGCM3_2_S": {1: (3.0, 4.0), 2: (3.0, 0.0), 3: (0.0, 4.0), 4: (0.0, 4.0), 5: (3.0, 4.0)},
    "EC_Earth3P_HR": {1: (2.0, 5.0), 2: (2.0, 0.0), 3: (0.0, 5.0), 4: (0.0, 5.0), 5: (2.0, 5.0)},
}


# ===========================================================================
# Implémentation de référence indépendante (Python pur, sans pandas ni numpy)
# ===========================================================================
def reference_independante(objet, id_culture):
    """Recalcule (gdd, gel, stress, bilan) moyens avec des boucles jour par jour sur le JSON brut."""
    c = CULTURES[id_culture]
    lat = float(objet["metadonnees"]["latitude"])
    an_debut, an_fin = HORIZONS[objet["metadonnees"]["id_horizon"]]
    jours = {date.fromisoformat(j["date"]): j for j in objet["series_meteo"]}
    (md, jd, od), (mf, jf, of) = CYCLES[id_culture]
    cumul = [0.0, 0.0, 0.0, 0.0]
    for an in range(an_debut, an_fin + 1):
        d, fin = date(an + od, md, jd), date(an + of, mf, jf)
        while d <= fin:
            j = jours[d]
            if all(j[k] is not None for k in COLONNES):
                tx = min(j["t_max"], 30.0) if id_culture == 3 else j["t_max"]
                cumul[0] += max(0.0, (j["t_min"] + tx) / 2 - c["t_base"])
                if d.month in (4, 5) and j["t_min"] <= c["seuil_gel"]:
                    cumul[1] += 1
                if d.month in (6, 7, 8) and j["t_max"] >= c["stress"]:
                    cumul[2] += 1
                et0_h = et0_hargreaves(j["t_min"], j["t_max"], j["t_moy"], lat, d.timetuple().tm_yday)
                cumul[3] += j["precip"] - et0_h
            d += timedelta(days=1)
    n = an_fin - an_debut + 1
    return tuple(v / n for v in cumul)


# ===========================================================================
# Tests (chaque test lève AssertionError s'il échoue)
# ===========================================================================
def _df(lignes):
    """lignes : (date, t_min, t_max, precip, et0) -> DataFrame au format interne."""
    df = pd.DataFrame(lignes, columns=["date", "t_min", "t_max", "precip", "et0"])
    df["date"] = pd.to_datetime(df["date"])
    df["t_moy"] = (df["t_min"] + df["t_max"]) / 2
    return df


def test_hargreaves_fao56():
    """FAO-56, exemple 8 : latitude 20°S, 3 septembre (jour 246) -> Ra = 32,2 MJ/m²/j."""
    ra_mj = rayonnement_extraterrestre_mm(-20.0, 246) / 0.408
    assert abs(ra_mj - 32.2) < 0.1, f"Ra = {ra_mj:.2f} MJ/m²/j au lieu de 32,2"
    assert et0_hargreaves(10.0, 10.0, 10.0, 47.0, 180) == 0.0, "amplitude thermique nulle -> ET0 nulle"


def test_gdd_calcul_a_la_main():
    # Blé (t_base 0), campagne 2045 : (0+10)/2 = 5 ; (4+12)/2 = 8 ; (-6+2)/2 = -2 -> 0 (jamais négatif) => 13
    df = _df([("2044-12-10", 0.0, 10.0, 8.0, 2.5), ("2044-12-11", 4.0, 12.0, 0.0, 3.0), ("2044-12-12", -6.0, 2.0, 0.0, 1.0)])
    gdd, gel, stress, bilan = indicateurs_campagne(df, 1, 2045, 47.32)
    assert gdd == 13.0, gdd
    assert (gel, stress) == (0, 0)
    et0_attendu = sum(
        et0_hargreaves(r.t_min, r.t_max, r.t_moy, 47.32, int(r.date.dayofyear))
        for r in df.itertuples()
    )
    assert abs(bilan - (8.0 - et0_attendu)) < 1e-9, bilan


def test_gdd_mais_plafonne_a_30():
    # Maïs (t_base 6), t_max 40 -> plafonnée à 30 : (10+30)/2 - 6 = 14 ; le stress, lui, utilise la t_max réelle (40 >= 35)
    df = _df([("2045-06-01", 10.0, 40.0, 0.0, 0.0)])
    gdd, _, stress, _ = indicateurs_campagne(df, 3, 2045, 47.32)
    assert gdd == 14.0, gdd
    assert stress == 1


def test_gel_seuil_inclus():
    # Vigne (seuil −2,0) : −2,0 compté (cas limite), −2,1 compté, −1,9 non compté
    df = _df([("2045-04-20", -2.0, 8.0, 0, 0), ("2045-04-21", -1.9, 8.0, 0, 0), ("2045-04-22", -2.1, 8.0, 0, 0)])
    assert indicateurs_campagne(df, 5, 2045, 47.32)[1] == 2


def test_gel_fenetre_avril_mai():
    # Blé (seuil −4) : mars (hors fenêtre) non compté, 31 mai compté, 1er juin non compté
    df = _df([("2045-03-10", -10.0, 0.0, 0, 0), ("2045-05-31", -5.0, 5.0, 0, 0), ("2045-06-01", -5.0, 5.0, 0, 0)])
    assert indicateurs_campagne(df, 1, 2045, 47.32)[1] == 1


def test_stress_seuil_inclus_et_fenetre():
    # Blé (stress 30) : 30,0 compté (cas limite), 29,9 non compté, mai (hors fenêtre juin-août) non compté
    df = _df([("2045-07-01", 15.0, 30.0, 0, 0), ("2045-07-02", 15.0, 29.9, 0, 0), ("2045-05-31", 15.0, 35.0, 0, 0)])
    assert indicateurs_campagne(df, 1, 2045, 47.32)[2] == 1


def test_annee_sans_gel():
    df = _df([(f"2045-04-{j:02d}", 3.0, 12.0, 0, 0) for j in range(1, 31)])
    assert indicateurs_campagne(df, 1, 2045, 47.32)[1] == 0


def test_verdict_limites():
    ble = 1  # gdd_mat 2150, eau 450 -> seuils de bilan : -112.5 (viable) / -225.0 (non viable à -0,5×450)
    assert verdict(2150.0, 0, 2, -112.5, ble) == "VIABLE"          # bilan = -0,25 × 450 exactement : encore viable (>=)
    assert verdict(2150.0, 0, 2, -112.6, ble) == "A_RISQUE"
    assert verdict(2149.9, 0, 0, 0.0, ble) == "NON_VIABLE"          # GDD sous la maturité
    assert verdict(2150.0, 5, 0, 0.0, ble) == "NON_VIABLE"          # gel >= 5
    assert verdict(2150.0, 4, 0, 0.0, ble) == "A_RISQUE"
    assert verdict(2150.0, 0, 10, 0.0, ble) == "NON_VIABLE"         # stress >= 10
    assert verdict(2150.0, 0, 9, 0.0, ble) == "A_RISQUE"
    assert verdict(2150.0, 1, 0, 0.0, ble) == "A_RISQUE"            # un seul jour de gel suffit à sortir de VIABLE
    assert verdict(2150.0, 0, 0, -225.0, ble) == "A_RISQUE"         # -0,5 × 450 exactement : pas encore NON_VIABLE (<)
    assert verdict(2150.0, 0, 0, -225.1, ble) == "NON_VIABLE"


def test_evenements_connus_par_construction():
    """Gel et stress attendus (écrits en dur, indépendants du code) pour 5 cultures x 2 modèles."""
    for obj in generer_serie_synthetique():
        nom = obj["metadonnees"]["nom_modele"]
        for id_c, (gel_att, stress_att) in ATTENDU_CONSTRUCTION[nom].items():
            o = copy.deepcopy(obj)
            o["metadonnees"]["id_culture"] = id_c
            ind = calculer_objet(o, 1)["indicateurs_calcules"]
            assert (ind["nb_jours_gel"], ind["nb_jours_stress_th"]) == (gel_att, stress_att), \
                f"{nom} culture {id_c} : obtenu ({ind['nb_jours_gel']}, {ind['nb_jours_stress_th']}), attendu ({gel_att}, {stress_att})"


def test_gdd_bilan_contre_reference_independante():
    """GDD et bilan Hargreaves (pandas/numpy) comparés à une seconde implémentation en Python pur."""
    for obj in generer_serie_synthetique():
        for id_c in CULTURES:
            o = copy.deepcopy(obj)
            o["metadonnees"]["id_culture"] = id_c
            ind = calculer_objet(o, 1)["indicateurs_calcules"]
            gdd, gel, stress, bilan = reference_independante(o, id_c)
            assert abs(ind["gdd_cumul_moyen"] - gdd) <= 0.06, (id_c, ind["gdd_cumul_moyen"], gdd)
            assert abs(ind["bilan_hydrique_mm"] - bilan) <= 0.06, (id_c, ind["bilan_hydrique_mm"], bilan)
            assert abs(ind["nb_jours_gel"] - gel) <= 0.06 and abs(ind["nb_jours_stress_th"] - stress) <= 0.06


def test_valeur_manquante():
    """Une t_min nulle dans le cycle du blé est ignorée : pas de NaN, GDD et bilan Hargreaves conformes."""
    obj = generer_serie_synthetique()[0]
    base = calculer_objet(obj, 1)["indicateurs_calcules"]
    trou = copy.deepcopy(obj)
    for j in trou["series_meteo"]:
        if j["date"] == "2045-03-15":
            j["t_min"] = None
    ind = calculer_objet(trou, 1)["indicateurs_calcules"]
    assert not math.isnan(ind["gdd_cumul_moyen"])
    assert ind["gdd_cumul_moyen"] < base["gdd_cumul_moyen"], "le jour manquant doit être ignoré, pas compté"
    gdd_ref, _, _, bilan_ref = reference_independante(trou, 1)
    assert abs(ind["gdd_cumul_moyen"] - gdd_ref) <= 0.06
    assert abs(ind["bilan_hydrique_mm"] - bilan_ref) <= 0.06
    assert ind["bilan_hydrique_mm"] != base["bilan_hydrique_mm"]


def test_entrees_invalides_refusees():
    obj = generer_serie_synthetique()[0]
    cas = {}
    tronque = copy.deepcopy(obj); tronque["series_meteo"] = [j for j in tronque["series_meteo"] if j["date"] < "2046-01-01"]
    cas["série tronquée"] = tronque
    modele = copy.deepcopy(obj); modele["metadonnees"]["nom_modele"] = "AUTRE"
    cas["modèle inconnu"] = modele
    culture = copy.deepcopy(obj); culture["metadonnees"]["id_culture"] = 9
    cas["culture inconnue"] = culture
    colonne = copy.deepcopy(obj)
    for j in colonne["series_meteo"]:
        del j["et0"]
    cas["colonne et0 manquante"] = colonne
    horizon = copy.deepcopy(obj); horizon["metadonnees"].update(id_horizon=2, horizon="2030-2039")
    cas["période incohérente avec l'horizon"] = horizon
    for nom, o in cas.items():
        try:
            calculer_objet(o, 1)
        except ValueError:
            continue
        raise AssertionError(f"entrée invalide acceptée : {nom}")
    try:
        valider_analyse([obj, copy.deepcopy(obj)])
    except ValueError:
        return
    raise AssertionError("modèle en double accepté")


def test_bout_en_bout_format_contrat():
    """Fichier JSON écrit -> lu -> calculé -> fichier JSON de sortie conforme au §2."""
    with tempfile.TemporaryDirectory() as tmp:
        entree, sortie = os.path.join(tmp, "e.json"), os.path.join(tmp, "s.json")
        with open(entree, "w", encoding="utf-8") as f:
            json.dump(generer_serie_synthetique(), f)
        calculer_fichier(entree, sortie, verbeux=False)
        with open(sortie, encoding="utf-8") as f:
            res = json.load(f)
    assert isinstance(res, list) and len(res) == 2
    for o, nom in zip(res, MODELES):
        assert set(o) == {"metadonnees_jointure", "indicateurs_calcules", "verdict"}
        mj = o["metadonnees_jointure"]
        assert set(mj) == {"id_fait", "code_insee", "id_culture", "id_horizon", "id_modele", "nom_modele", "id_session"}
        assert mj["nom_modele"] == nom and mj["id_modele"] == MODELES[nom]
        assert set(o["indicateurs_calcules"]) == {"gdd_cumul_moyen", "nb_jours_gel", "nb_jours_stress_th", "bilan_hydrique_mm"}
        assert all(isinstance(v, float) for v in o["indicateurs_calcules"].values())
        assert o["verdict"] in {"VIABLE", "A_RISQUE", "NON_VIABLE"}
    assert res[0]["metadonnees_jointure"]["id_fait"] != res[1]["metadonnees_jointure"]["id_fait"]
    assert res[0]["indicateurs_calcules"]["nb_jours_gel"] == 3.0 and res[1]["indicateurs_calcules"]["nb_jours_gel"] == 2.0


def test_controle_et0_detecte_une_anomalie():
    obj = generer_serie_synthetique()[0]
    lat = obj["metadonnees"]["latitude"]
    coherent = copy.deepcopy(obj)
    for j in coherent["series_meteo"]:
        j["et0"] = et0_hargreaves(j["t_min"], j["t_max"], j["t_moy"], lat, date.fromisoformat(j["date"]).timetuple().tm_yday)
    assert 0.99 <= ratio_et0(coherent) <= 1.01
    exagere = copy.deepcopy(coherent)
    for j in exagere["series_meteo"]:
        j["et0"] *= 1.8
    assert ratio_et0(exagere) > RATIO_ET0_MAX, "une ET0 1,8x trop forte doit déclencher l'alerte"


def test_structure_serie_exemple(chemin="series-exemple.json"):
    """Vérifie que series-exemple.json, s'il est présent, reste valide et calculable sans erreur."""
    if not os.path.exists(chemin):
        return "ignoré (fichier absent)"
    with open(chemin, encoding="utf-8") as f:
        payload = json.load(f)
    objets = payload if isinstance(payload, list) else [payload]
    valider_analyse(objets)
    for obj in objets:
        res = calculer_objet(obj, 1)
        assert set(res) == {"metadonnees_jointure", "indicateurs_calcules", "verdict"}


TESTS = [
    test_hargreaves_fao56, test_gdd_calcul_a_la_main, test_gdd_mais_plafonne_a_30, test_gel_seuil_inclus,
    test_gel_fenetre_avril_mai, test_stress_seuil_inclus_et_fenetre, test_annee_sans_gel, test_verdict_limites,
    test_evenements_connus_par_construction, test_gdd_bilan_contre_reference_independante, test_valeur_manquante,
    test_entrees_invalides_refusees, test_bout_en_bout_format_contrat, test_controle_et0_detecte_une_anomalie,
    test_structure_serie_exemple,
]


def executer_tests(chemin_exemple="series-exemple.json"):
    echecs = []
    print(f"=== Tests ({len(TESTS)}) ===")
    for t in TESTS:
        try:
            info = t(chemin_exemple) if t is test_structure_serie_exemple else t()
            print(f"  OK     {t.__name__}" + (f"  [{info}]" if info else ""))
        except Exception as e:
            echecs.append(t.__name__)
            print(f"  ECHEC  {t.__name__} : {type(e).__name__}: {e}")
    print(f"=== {len(TESTS) - len(echecs)}/{len(TESTS)} tests réussis ===\n")
    return not echecs


def main(argv):
    if "--generer" in argv:
        with open("series-synthetique.json", "w", encoding="utf-8") as f:
            json.dump(generer_serie_synthetique(), f, ensure_ascii=False)
        print("series-synthetique.json écrit (2 objets, 3 806 jours chacun).")
        return 0
    args = [a for a in argv if not a.startswith("--")]
    chemin_entree = args[0] if args else "series-exemple.json"
    chemin_sortie = args[1] if len(args) > 1 else "indicateurs-sortie.json"

    if "--sans-tests" not in argv and not executer_tests(chemin_entree):
        print("ARRÊT : au moins un test a échoué, le calcul n'est pas lancé.", file=sys.stderr)
        return 1
    objets, _ = calculer_fichier(chemin_entree, chemin_sortie)
    afficher_controle_et0(objets)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError, json.JSONDecodeError) as e:
        print(f"ERREUR : {e}", file=sys.stderr)
        sys.exit(1)