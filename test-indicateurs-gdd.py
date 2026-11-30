import json
import os
import sys

import matplotlib.pyplot as plt
import mysql.connector
import numpy as np
import pandas as pd
from dotenv import load_dotenv

# Charge les variables depuis le fichier .env situé dans le dossier courant
load_dotenv()

# ===========================================================================
# Configuration Base de Données (AlwaysData)
# ===========================================================================
DB_CONFIG = {
    "host": os.environ["DB_HOST"],
    "database": os.environ["DB_NAME"],
    "user": os.environ["DB_USER"],
    "password": os.environ["DB_PASSWORD"],
    "charset": "utf8mb4",
}

# ===========================================================================
# Référentiels (Dim_Modele, Dim_Horizon, Dim_Culture)
# ===========================================================================
MODELES = {"MRI_AGCM3_2_S": 1, "EC_Earth3P_HR": 2}
MODELES_INV = {v: k for k, v in MODELES.items()}
HORIZONS = {1: (2020, 2029), 2: (2030, 2039), 3: (2040, 2049)}  # id_horizon -> (annee_debut, annee_fin)

CULTURES = {
    1: {"nom": "Blé tendre (hiver)", "t_base": 0.0,  "gdd_mat": 2150.0},
    2: {"nom": "Colza (hiver)",      "t_base": 5.0,  "gdd_mat": 2200.0},
    3: {"nom": "Maïs grain",         "t_base": 6.0,  "gdd_mat": 1600.0},
    4: {"nom": "Pomme de terre",     "t_base": 7.0,  "gdd_mat": 1500.0},
    5: {"nom": "Vigne (cuve)",       "t_base": 10.0, "gdd_mat": 1300.0},
}

# Fenêtre culturale de la campagne N : ((mois, jour, décalage d'année) début, (mois, jour, décalage) fin)
CYCLES = {
    1: ((10, 15, -1), (7, 31, 0)),
    2: ((8, 20, -1), (7, 15, 0)),
    3: ((4, 20, 0), (10, 15, 0)),
    4: ((4, 15, 0), (9, 15, 0)),
    5: ((4, 1, 0), (10, 31, 0)),
}

# Colonnes strictement nécessaires pour le calcul du GDD
COLONNES_GDD = ["t_min", "t_max"]


# ===========================================================================
# Calcul de l'indicateur GDD
# ===========================================================================
def gdd_campagne(df, id_culture, annee):
    """Calcule le GDD cumulé d'une campagne (année N)."""
    cult = CULTURES[id_culture]
    (md, jd, od), (mf, jf, of) = CYCLES[id_culture]
    debut, fin = pd.Timestamp(annee + od, md, jd), pd.Timestamp(annee + of, mf, jf)
    cycle = df[(df["date"] >= debut) & (df["date"] <= fin)]

    # GDD : ((t_min + t_max) / 2) - t_base, jamais négatif ; t_max plafonnée à 30 °C pour le maïs
    tx = np.minimum(cycle["t_max"], 30.0) if id_culture == 3 else cycle["t_max"]
    gdd = float(np.maximum(0.0, (cycle["t_min"] + tx) / 2.0 - cult["t_base"]).sum())
    return gdd


def valider_objet(objet):
    """Vérifie un objet d'entrée (§1). Lève ValueError avec un message explicite si le contrat n'est pas respecté."""
    if not isinstance(objet, dict) or "metadonnees" not in objet or "series_meteo" not in objet:
        raise ValueError("objet sans clés 'metadonnees' / 'series_meteo'")
    meta = objet["metadonnees"]
    manquantes = {"code_insee", "id_culture", "id_horizon", "nom_modele", "id_session"} - set(meta)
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
    for col in {"date"} | set(COLONNES_GDD):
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


def calculer_objet(objet):
    """Traite un objet d'entrée (1 modèle) -> dictionnaire prêt pour l'insertion en BDD (GDD uniquement)."""
    valider_objet(objet)
    meta = objet["metadonnees"]
    id_culture, id_horizon = meta["id_culture"], meta["id_horizon"]
    an_debut, an_fin = HORIZONS[id_horizon]

    df = pd.DataFrame(objet["series_meteo"])
    df["date"] = pd.to_datetime(df["date"])
    nb_avant = len(df)
    df = df.dropna(subset=COLONNES_GDD)  # jours avec valeur manquante ignorés
    if len(df) < nb_avant:
        print(f"  Info [{meta['nom_modele']}] : {nb_avant - len(df)} jour(s) avec valeur manquante ignoré(s).")

    # Calcul année par année, puis moyenne sur les 10 campagnes de l'horizon
    annuels = [gdd_campagne(df, id_culture, an) for an in range(an_debut, an_fin + 1)]
    gdd_moyen = round(float(np.mean(annuels)), 1)

    return {
        "code_insee": str(meta["code_insee"]),
        "id_culture": id_culture,
        "id_horizon": id_horizon,
        "id_modele": MODELES[meta["nom_modele"]],
        "id_session": meta["id_session"],
        "gdd_cumul_moyen": gdd_moyen,
        "nb_jours_gel": None,
        "nb_jours_stress_th": None,
        "bilan_hydrique_mm": None,
        "verdict": None,
    }


def valider_analyse(objets):
    cles = {(o["metadonnees"]["code_insee"], o["metadonnees"]["id_culture"],
             o["metadonnees"]["id_horizon"], o["metadonnees"]["id_session"]) for o in objets if "metadonnees" in o}
    if len(cles) > 1:
        raise ValueError("les objets d'une même analyse doivent partager code_insee, id_culture, id_horizon et id_session")
    modeles = [o["metadonnees"].get("nom_modele") for o in objets if "metadonnees" in o]
    if len(set(modeles)) != len(modeles):
        raise ValueError(f"modèle présent en double : {modeles}")


def enregistrer_en_bdd(lignes_fact):
    """Insère ou met à jour les résultats dans la table Fact_Indicateur."""
    if not lignes_fact:
        return

    sql = """
        INSERT INTO Fact_Indicateur (
            code_insee, id_culture, id_horizon, id_modele, id_session,
            gdd_cumul_moyen, nb_jours_gel, nb_jours_stress_th, bilan_hydrique_mm, verdict
        ) VALUES (
            %(code_insee)s, %(id_culture)s, %(id_horizon)s, %(id_modele)s, %(id_session)s,
            %(gdd_cumul_moyen)s, %(nb_jours_gel)s, %(nb_jours_stress_th)s, %(bilan_hydrique_mm)s, %(verdict)s
        )
        ON DUPLICATE KEY UPDATE
            id_session = VALUES(id_session),
            gdd_cumul_moyen = VALUES(gdd_cumul_moyen),
            nb_jours_gel = VALUES(nb_jours_gel),
            nb_jours_stress_th = VALUES(nb_jours_stress_th),
            bilan_hydrique_mm = VALUES(bilan_hydrique_mm),
            verdict = VALUES(verdict)
    """

    conn = mysql.connector.connect(**DB_CONFIG)
    try:
        with conn.cursor() as cursor:
            cursor.executemany(sql, lignes_fact)
        conn.commit()
    finally:
        conn.close()


# ===========================================================================
# Restitution depuis la BDD : Tableau console + Graphique d'évolution (sans fichier)
# ===========================================================================
def charger_donnees_culture(id_culture, code_insee=None):
    """Récupère toutes les lignes de Fact_Indicateur pour une culture (et éventuellement une commune)."""
    sql = """
        SELECT code_insee, id_culture, id_horizon, id_modele, gdd_cumul_moyen
        FROM Fact_Indicateur
        WHERE id_culture = %s
    """
    params = [id_culture]
    if code_insee is not None:
        sql += " AND code_insee = %s"
        params.append(str(code_insee))
    sql += " ORDER BY code_insee, id_horizon, id_modele"

    conn = mysql.connector.connect(**DB_CONFIG)
    try:
        with conn.cursor(dictionary=True) as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall()
    finally:
        conn.close()


def restituer_evolution_bdd(id_culture, code_insee=None):
    """Affiche le tableau complet et le graphique d'évolution du GDD depuis la base de données."""
    lignes_bdd = charger_donnees_culture(id_culture, code_insee)
    if not lignes_bdd:
        print("Aucune donnée trouvée en base pour cette culture.")
        return

    cult = CULTURES[id_culture]

    # 1. Construction et affichage du tableau récapitulatif
    lignes_tableau = []
    for l in lignes_bdd:
        an_deb, an_fin = HORIZONS[l["id_horizon"]]
        gdd = float(l["gdd_cumul_moyen"])
        lignes_tableau.append({
            "Commune": l["code_insee"],
            "Culture": cult["nom"],
            "Horizon": f"{an_deb}-{an_fin}",
            "id_horizon": l["id_horizon"],
            "Modèle": MODELES_INV.get(l["id_modele"], f"Modèle {l['id_modele']}"),
            "GDD cumulé moyen (°C·j)": gdd,
            "Seuil maturité (°C·j)": cult["gdd_mat"],
            "Atteint": "Oui" if gdd >= cult["gdd_mat"] else "Non",
        })

    df_res = pd.DataFrame(lignes_tableau)
    print("\n=== Évolution en base de données (Tableau) ===")
    print(df_res.drop(columns=["id_horizon"]).to_string(index=False))
    print("=" * 45 + "\n")

    # 2. Graphique d'évolution par horizon et par modèle (affichage direct sans création de fichier)
    # Si plusieurs communes existent en base pour cette culture, on regroupe par (Commune, Modèle)
    horizons_presents = sorted(df_res["id_horizon"].unique())
    labels_horizons = [f"{HORIZONS[h][0]}-{HORIZONS[h][1]}" for h in horizons_presents]

    fig, ax = plt.subplots(figsize=(8, 4.8))
    couleurs = ["#2e86de", "#10ac84", "#ff9f43", "#5f27cd"]

    groupes = list(df_res.groupby(["Commune", "Modèle"]))
    for idx, ((comm, mod), grp) in enumerate(groupes):
        grp_trie = grp.sort_values("id_horizon")
        x_vals = [f"{HORIZONS[h][0]}-{HORIZONS[h][1]}" for h in grp_trie["id_horizon"]]
        y_vals = grp_trie["GDD cumulé moyen (°C·j)"].tolist()

        etiquette = f"{mod} ({comm})" if code_insee is None and df_res["Commune"].nunique() > 1 else mod
        couleur = couleurs[idx % len(couleurs)]

        ax.plot(x_vals, y_vals, marker="o", linewidth=2.2, markersize=7, color=couleur, label=etiquette, zorder=3)

        # Affichage de la valeur au-dessus de chaque point
        for x, y in zip(x_vals, y_vals):
            ax.annotate(f"{y:.1f}", (x, y), textcoords="offset points", xytext=(0, 8),
                        ha="center", fontweight="bold", fontsize=9, color=couleur)

    # Ligne horizontale pour le seuil de maturité
    seuil_mat = cult["gdd_mat"]
    ax.axhline(seuil_mat, color="#ee5253", linestyle="--", linewidth=1.8, zorder=2,
               label=f"Seuil maturité ({seuil_mat:.0f} °C·j)")

    # Forcer l'ordre chronologique des horizons sur l'axe X
    ax.set_xticks(range(len(labels_horizons)))
    ax.set_xticklabels(labels_horizons)

    titre_commune = f"Commune {code_insee}" if code_insee else "Toutes communes"
    ax.set_title(f"Évolution du GDD cumulé moyen — {cult['nom']}\n({titre_commune})")
    ax.set_xlabel("Horizon climatique")
    ax.set_ylabel("GDD cumulé moyen (°C·j)")

    toutes_valeurs = df_res["GDD cumulé moyen (°C·j)"].tolist() + [seuil_mat]
    ax.set_ylim(min(toutes_valeurs) * 0.85, max(toutes_valeurs) * 1.12)
    ax.grid(True, linestyle=":", alpha=0.6, zorder=0)
    ax.legend()

    plt.tight_layout()
    plt.show()
    plt.close(fig)


def calculer_et_inserer(chemin_entree, verbeux=True):
    with open(chemin_entree, encoding="utf-8") as f:
        payload = json.load(f)
    objets = payload if isinstance(payload, list) else [payload]
    valider_analyse(objets)

    lignes_fact = [calculer_objet(o) for o in objets]
    enregistrer_en_bdd(lignes_fact)

    if verbeux:
        print(f"{len(objets)} objet(s) lu(s) dans '{chemin_entree}' -> inséré(s)/mis à jour dans 'Fact_Indicateur'.")
        # On récupère la culture et la commune traitées pour afficher toute leur évolution en BDD
        id_culture = lignes_fact[0]["id_culture"]
        code_insee = lignes_fact[0]["code_insee"]
        restituer_evolution_bdd(id_culture=id_culture, code_insee=code_insee)
    return objets, lignes_fact


# ===========================================================================
# Tests mis en commentaire
# ===========================================================================
"""
def _df(lignes):
    df = pd.DataFrame(lignes, columns=["date", "t_min", "t_max"])
    df["date"] = pd.to_datetime(df["date"])
    return df

def test_gdd_calcul_a_la_main():
    df = _df([("2044-12-10", 0.0, 10.0), ("2044-12-11", 4.0, 12.0), ("2044-12-12", -6.0, 2.0)])
    assert gdd_campagne(df, 1, 2045) == 13.0

def test_gdd_mais_plafonne_a_30():
    df = _df([("2045-06-01", 10.0, 40.0)])
    assert gdd_campagne(df, 3, 2045) == 14.0
"""


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    chemin_entree = args[0] if args else "series-exemple.json"

    calculer_et_inserer(chemin_entree)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError, json.JSONDecodeError, mysql.connector.Error, KeyError) as e:
        print(f"ERREUR : {e}", file=sys.stderr)
        sys.exit(1)