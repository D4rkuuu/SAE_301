"""Tests du module indicateurs (pôle DATA) : entrée §1 et sortie §2 du contrat d'interface v1.8."""
import copy
import json
import math
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent
for candidate in (ROOT, ROOT.parent, ROOT.parent / "DEV", ROOT / "DEV"):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

import indicateurs as ind_mod_import  # noqa: E402


@pytest.fixture(scope="module")
def ind_mod():
    return ind_mod_import


# ---------------------------------------------------------------------------
# Jeu de données synthétique conforme au contrat §1 (1 objet par modèle)
# ---------------------------------------------------------------------------
def generer_serie_synthetique(id_culture=1, id_horizon=3, code_insee="21231", latitude=47.32):
    """Retourne 2 objets (MRI_AGCM3_2_S, EC_Earth3P_HR) au format §1, déterministes."""
    an_debut, an_fin = ind_mod_import.HORIZONS[id_horizon]
    debut, fin = date(an_debut - 1, 8, 1), date(an_fin, 12, 31)
    nb = (fin - debut).days + 1
    objets = []
    for k, (nom, decalage) in enumerate([("MRI_AGCM3_2_S", 0.0), ("EC_Earth3P_HR", 0.8)]):
        rng = np.random.default_rng(42 + k)
        series = []
        for i in range(nb):
            d = debut + timedelta(days=i)
            saison = math.sin(2 * math.pi * (d.timetuple().tm_yday - 110) / 365.25)
            t_moy_base = 11.0 + 10.0 * saison + decalage
            t_min = round(t_moy_base - 5.0 + rng.normal(0, 3.0), 1)
            t_max = round(t_moy_base + 5.0 + rng.normal(0, 3.0), 1)
            if t_max <= t_min:
                t_max = round(t_min + 1.0, 1)
            precip = round(float(rng.exponential(4.0)) if rng.random() < 0.3 else 0.0, 1)
            et0 = round(max(0.2, 2.2 + 2.0 * saison + rng.normal(0, 0.3)), 2)
            series.append({"date": d.isoformat(), "t_min": t_min, "t_max": t_max,
                           "t_moy": round((t_min + t_max) / 2, 1), "precip": precip, "et0": et0})
        objets.append({
            "metadonnees": {
                "code_insee": code_insee, "nom_commune": "Dijon", "latitude": latitude, "longitude": 5.04,
                "id_culture": id_culture, "id_horizon": id_horizon,
                "horizon": f"{an_debut}-{an_fin}", "nom_modele": nom, "id_session": "a3f9c2e1-7b4d",
            },
            "series_meteo": series,
        })
    return objets


def _ra_mm(lat, doy):
    """Ra FAO-56 (mm/j), réécrit indépendamment du module testé."""
    phi = lat * math.pi / 180
    dr = 1 + 0.033 * math.cos(2 * math.pi / 365 * doy)
    dec = 0.409 * math.sin(2 * math.pi / 365 * doy - 1.39)
    x = -math.tan(phi) * math.tan(dec)
    ws = math.pi / 2 - math.atan(x / math.sqrt(1 - x * x))
    ra = 24 * 60 / math.pi * 0.082 * dr * (ws * math.sin(phi) * math.sin(dec)
                                           + math.cos(phi) * math.cos(dec) * math.sin(ws))
    return ra * 0.408


def reference_independante(objet, id_culture):
    """Calcul de référence en Python pur (boucles, sans pandas) : (gdd, gel, stress, bilan) moyens sur l'horizon."""
    c = ind_mod_import.CULTURES[id_culture]
    (md, jd, od), (mf, jf, of) = ind_mod_import.CYCLES[id_culture]
    lat = objet["metadonnees"]["latitude"]
    an_debut, an_fin = ind_mod_import.HORIZONS[objet["metadonnees"]["id_horizon"]]
    jours = [(date.fromisoformat(j["date"]), j) for j in objet["series_meteo"]
             if all(j[k] is not None for k in ("t_min", "t_max", "t_moy", "precip", "et0"))]
    res = []
    for an in range(an_debut, an_fin + 1):
        d0, d1 = date(an + od, md, jd), date(an + of, mf, jf)
        gdd = gel = stress = bilan = 0.0
        for d, j in jours:
            if not d0 <= d <= d1:
                continue
            tx = min(j["t_max"], 30.0) if id_culture == 3 else j["t_max"]
            gdd += max(0.0, (j["t_min"] + tx) / 2 - c["t_base"])
            if d.month in (4, 5) and j["t_min"] <= c["seuil_gel"]:
                gel += 1
            if d.month in (6, 7, 8) and j["t_max"] >= c["stress"]:
                stress += 1
            et0 = 0.0023 * _ra_mm(lat, d.timetuple().tm_yday) * (j["t_moy"] + 17.8) \
                * math.sqrt(max(j["t_max"] - j["t_min"], 0.0))
            bilan += j["precip"] - et0
        res.append((gdd, gel, stress, bilan))
    return tuple(sum(x) / len(res) for x in zip(*res))


def _df_jours(lignes):
    df = pd.DataFrame(lignes, columns=["date", "t_min", "t_max", "precip", "et0"])
    df["date"] = pd.to_datetime(df["date"])
    df["t_moy"] = (df["t_min"] + df["t_max"]) / 2.0
    return df


# ---------------------------------------------------------------------------
# Entrée §1
# ---------------------------------------------------------------------------
def test_format_entree_contrat():
    for o in generer_serie_synthetique():
        assert set(o) == {"metadonnees", "series_meteo"}
        assert {"code_insee", "latitude", "id_culture", "id_horizon", "nom_modele", "id_session"} <= set(o["metadonnees"])
        assert len(o["series_meteo"]) in (3805, 3806)  # 01/08/2039 -> 31/12/2049
        assert set(o["series_meteo"][0]) == {"date", "t_min", "t_max", "t_moy", "precip", "et0"}


@pytest.mark.parametrize("id_horizon", [1, 2, 3])
def test_trois_horizons_acceptes(ind_mod, id_horizon):
    for o in generer_serie_synthetique(id_horizon=id_horizon):
        res = ind_mod.calculer_objet(o, 1)
        assert res["metadonnees_jointure"]["id_horizon"] == id_horizon


# ---------------------------------------------------------------------------
# Calculs
# ---------------------------------------------------------------------------
def test_hargreaves_fao56_et_anomalie_ratio(ind_mod):
    ra_mj = ind_mod.rayonnement_extraterrestre_mm(-20.0, 246) / 0.408
    assert abs(ra_mj - 32.2) < 0.1
    assert ind_mod.et0_hargreaves(10.0, 10.0, 10.0, 47.0, 180) == 0.0

    obj = generer_serie_synthetique()[0]
    lat = obj["metadonnees"]["latitude"]
    coherent = copy.deepcopy(obj)
    for j in coherent["series_meteo"]:
        doy = date.fromisoformat(j["date"]).timetuple().tm_yday
        j["et0"] = ind_mod.et0_hargreaves(j["t_min"], j["t_max"], j["t_moy"], lat, doy)
    assert 0.99 <= ind_mod.ratio_et0(coherent) <= 1.01

    exagere = copy.deepcopy(coherent)
    for j in exagere["series_meteo"]:
        j["et0"] *= 1.8
    assert ind_mod.ratio_et0(exagere) > ind_mod.RATIO_ET0_MAX


def test_gdd_plancher_et_plafond_mais(ind_mod):
    df = _df_jours([
        ("2044-12-10", 0.0, 10.0, 0.0, 0.0),
        ("2044-12-11", 4.0, 12.0, 0.0, 0.0),
        ("2044-12-12", -6.0, 2.0, 0.0, 0.0),
    ])
    gdd, _, _, _ = ind_mod.indicateurs_campagne(df, 1, 2045, 47.32)
    assert gdd == 13.0  # 5 + 8 + plancher 0

    df_mais = _df_jours([("2045-06-01", 10.0, 40.0, 0.0, 0.0)])
    gdd_m, _, stress_m, _ = ind_mod.indicateurs_campagne(df_mais, 3, 2045, 47.32)
    assert gdd_m == 14.0  # (10 + 30)/2 - 6
    assert stress_m == 1


@pytest.mark.parametrize("id_culture", [1, 2, 3, 4, 5])
def test_toutes_cultures_reference_independante(ind_mod, id_culture):
    for obj in generer_serie_synthetique(id_culture=id_culture):
        res = ind_mod.calculer_objet(obj, 1)
        ind = res["indicateurs_calcules"]
        gdd_ref, gel_ref, stress_ref, bilan_ref = reference_independante(obj, id_culture)
        assert abs(ind["gdd_cumul_moyen"] - gdd_ref) <= 0.06
        assert abs(ind["bilan_hydrique_mm"] - bilan_ref) <= 0.06
        assert abs(ind["nb_jours_gel"] - gel_ref) <= 0.06
        assert abs(ind["nb_jours_stress_th"] - stress_ref) <= 0.06
        assert res["verdict"] in {"VIABLE", "A_RISQUE", "NON_VIABLE"}


def test_verdict_seuils_et_fenetres(ind_mod):
    ble = 1  # gdd_mat=2150, eau=450 -> -112.5 / -225.0
    assert ind_mod.verdict(2150.0, 0, 2, -112.5, ble) == "VIABLE"
    assert ind_mod.verdict(2150.0, 1, 0, 0.0, ble) == "A_RISQUE"
    assert ind_mod.verdict(2150.0, 0, 0, -225.0, ble) == "A_RISQUE"
    assert ind_mod.verdict(2149.9, 0, 0, 0.0, ble) == "NON_VIABLE"
    assert ind_mod.verdict(2150.0, 5, 0, 0.0, ble) == "NON_VIABLE"
    assert ind_mod.verdict(2150.0, 0, 10, 0.0, ble) == "NON_VIABLE"
    assert ind_mod.verdict(2150.0, 0, 0, -225.1, ble) == "NON_VIABLE"

    # Gel : hors avril-mai ignoré, seuil inclus
    df_gel = _df_jours([
        ("2045-03-31", -10.0, 0.0, 0.0, 0.0),
        ("2045-04-20", -4.0, 6.0, 0.0, 0.0),
        ("2045-06-01", -10.0, 0.0, 0.0, 0.0),
    ])
    assert ind_mod.indicateurs_campagne(df_gel, 1, 2045, 47.32)[1] == 1

    # Stress : hors juin-août ignoré, seuil inclus
    df_stress = _df_jours([
        ("2045-05-31", 15.0, 40.0, 0.0, 0.0),
        ("2045-07-10", 15.0, 30.0, 0.0, 0.0),
        ("2045-09-01", 15.0, 40.0, 0.0, 0.0),
    ])
    assert ind_mod.indicateurs_campagne(df_stress, 1, 2045, 47.32)[2] == 1


# ---------------------------------------------------------------------------
# Validation de l'entrée
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("mutation", "attendu_extrait"),
    [
        (lambda o: o["metadonnees"].update({"nom_modele": "INCONNU"}), "nom_modele inconnu"),
        (lambda o: o["metadonnees"].update({"id_culture": 99}), "id_culture inconnu"),
        (lambda o: o["metadonnees"].update({"id_horizon": 9}), "id_horizon inconnu"),
        (lambda o: o["metadonnees"].pop("id_session"), "métadonnées manquantes"),
        (lambda o: [j.pop("et0", None) for j in o["series_meteo"]], "colonne 'et0' manquante"),
        (lambda o: o["series_meteo"].append(copy.deepcopy(o["series_meteo"][0])), "dates en double"),
        (lambda o: o["series_meteo"].__setitem__(0, {**o["series_meteo"][0], "date": "pas-une-date"}), "dates invalides"),
        (lambda o: o.update({"series_meteo": []}), "series_meteo vide"),
        (lambda o: o["series_meteo"].pop(100), "discontinue"),
    ],
)
def test_entrees_invalides_messages(ind_mod, mutation, attendu_extrait):
    obj = generer_serie_synthetique()[0]
    mutation(obj)
    with pytest.raises(ValueError, match=attendu_extrait):
        ind_mod.calculer_objet(obj, 1)


def test_validation_contrat_et_format_sortie(ind_mod):
    serie = generer_serie_synthetique()
    obj = serie[0]

    tronque = copy.deepcopy(obj)
    tronque["series_meteo"] = tronque["series_meteo"][:-1]
    with pytest.raises(ValueError, match="période incohérente|discontinue"):
        ind_mod.calculer_objet(tronque, 1)

    autre = copy.deepcopy(serie[1])
    autre["metadonnees"]["code_insee"] = "67482"
    with pytest.raises(ValueError, match="même analyse"):
        ind_mod.valider_analyse([obj, autre])

    with pytest.raises(ValueError, match="double"):
        ind_mod.valider_analyse([obj, copy.deepcopy(obj)])


# ---------------------------------------------------------------------------
# Sortie §2
# ---------------------------------------------------------------------------
def test_format_sortie_contrat(ind_mod):
    serie = generer_serie_synthetique()
    out = [ind_mod.calculer_objet(o, 100 + i) for i, o in enumerate(serie, start=1)]
    assert [o["metadonnees_jointure"]["id_fait"] for o in out] == [101, 102]
    assert [o["metadonnees_jointure"]["id_modele"] for o in out] == [1, 2]
    assert [o["metadonnees_jointure"]["nom_modele"] for o in out] == ["MRI_AGCM3_2_S", "EC_Earth3P_HR"]
    for o, src in zip(out, serie):
        assert set(o) == {"metadonnees_jointure", "indicateurs_calcules", "verdict"}
        assert set(o["metadonnees_jointure"]) == {"id_fait", "code_insee", "id_culture", "id_horizon",
                                                  "id_modele", "nom_modele", "id_session"}
        assert set(o["indicateurs_calcules"]) == {"gdd_cumul_moyen", "nb_jours_gel",
                                                  "nb_jours_stress_th", "bilan_hydrique_mm"}
        assert all(isinstance(v, float) for v in o["indicateurs_calcules"].values())
        assert o["metadonnees_jointure"]["code_insee"] == src["metadonnees"]["code_insee"]
        assert o["metadonnees_jointure"]["id_session"] == src["metadonnees"]["id_session"]
        # 1 décimale (DECIMAL(x,1))
        assert all(round(v, 1) == v for v in o["indicateurs_calcules"].values())
        assert o["verdict"] in {"VIABLE", "A_RISQUE", "NON_VIABLE"}


def test_calculer_payload_dict_ou_liste(ind_mod):
    serie = generer_serie_synthetique()
    objets, sortie = ind_mod.calculer_payload(serie, verbeux=False)
    assert len(objets) == 2 and len(sortie) == 2
    objets1, sortie1 = ind_mod.calculer_payload(serie[0], verbeux=False)
    assert len(objets1) == 1 and sortie1[0] == sortie[0]


def test_valeur_manquante_et_fichier(ind_mod, tmp_path):
    obj = generer_serie_synthetique()[0]
    base = ind_mod.calculer_objet(obj, 1)["indicateurs_calcules"]

    trou = copy.deepcopy(obj)
    for j in trou["series_meteo"]:
        if j["date"] == "2045-03-15":
            j["t_min"] = None
    ind_trou = ind_mod.calculer_objet(trou, 1)["indicateurs_calcules"]
    assert not math.isnan(ind_trou["gdd_cumul_moyen"])
    assert ind_trou["gdd_cumul_moyen"] < base["gdd_cumul_moyen"]

    entree = tmp_path / "entree.json"
    entree.write_text(json.dumps(generer_serie_synthetique()), encoding="utf-8")
    objets, sortie = ind_mod.calculer_fichier(str(entree), verbeux=False)
    assert len(objets) == 2 and len(sortie) == 2
    assert json.loads(json.dumps(sortie, ensure_ascii=False)) == sortie  # sortie sérialisable en JSON


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))