import os
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import mysql.connector
import pandas as pd

# Configuration des 4 indicateurs de Fact_Indicateur
INDICATEURS = {
    "gdd_cumul_moyen": {
        "titre": "Évolution du GDD cumulé moyen",
        "ylabel": "GDD cumulé moyen (°C·j)",
        "unite": "°C·j",
        "seuil_type": "maturite",
    },
    "nb_jours_gel": {
        "titre": "Évolution du nombre de jours de gel",
        "ylabel": "Nombre de jours de gel",
        "unite": "j",
        "seuil_type": "zero",
    },
    "nb_jours_stress_th": {
        "titre": "Évolution du nombre de jours de stress thermique",
        "ylabel": "Nombre de jours de stress thermique",
        "unite": "j",
        "seuil_type": "zero",
    },
    "bilan_hydrique_mm": {
        "titre": "Évolution du bilan hydrique",
        "ylabel": "Bilan hydrique (mm)",
        "unite": "mm",
        "seuil_type": "equilibre",
    },
}

# Seuils de maturité par défaut (écrasés par Dim_Culture.gdd_maturite_cj si présent en BDD)
SEUILS_MATURITE_DEFAUT = {
    1: 2150.0,  # Blé tendre (hiver)
    2: 2200.0,  # Colza (hiver)
    3: 1600.0,  # Maïs grain
    4: 1500.0,  # Pomme de terre
    5: 1300.0,  # Vigne (cuve)
}

HORIZONS_DEFAUT = {
    1: (2020, 2029),
    2: (2040, 2049),
    3: (2070, 2099),
}


def charger_env():
    """Charge le fichier .env (dans le dossier courant ou parents) sans dépendance obligatoire."""
    try:
        from dotenv import load_dotenv
        for dossier in [Path(__file__).resolve().parent, *Path(__file__).resolve().parents]:
            env_path = dossier / ".env"
            if env_path.exists():
                load_dotenv(env_path, override=False)
                return
    except ImportError:
        pass

    for dossier in [Path(__file__).resolve().parent, *Path(__file__).resolve().parents]:
        env_path = dossier / ".env"
        if env_path.exists():
            for ligne in env_path.read_text(encoding="utf-8").splitlines():
                ligne = ligne.strip()
                if not ligne or ligne.startswith("#") or "=" not in ligne:
                    continue
                cle, val = ligne.split("=", 1)
                cle = cle.strip()
                val = val.strip().strip('"').strip("'")
                os.environ.setdefault(cle, val)
            return


def connecter_bdd():
    """Ouvre la connexion MySQL à partir des variables du .env."""
    charger_env()
    host = os.getenv("DB_HOST")
    database = os.getenv("DB_NAME")
    user = os.getenv("DB_USER")
    password = os.getenv("DB_PASSWORD")
    port = int(os.getenv("DB_PORT", "3306"))

    if not all([host, database, user, password]):
        raise RuntimeError(
            "Variables .env manquantes. Vérifiez DB_HOST, DB_NAME, DB_USER, DB_PASSWORD."
        )

    return mysql.connector.connect(
        host=host,
        port=port,
        database=database,
        user=user,
        password=password,
    )


def charger_donnees_completes(id_culture, code_insee=None):
    """Récupère les indicateurs + noms de commune, culture, modèle et horizons via SQL."""
    sql = """
        SELECT
            f.code_insee,
            COALESCE(c.nom, f.code_insee) AS nom_commune,
            f.id_culture,
            COALESCE(cu.nom, CONCAT('Culture ', f.id_culture)) AS nom_culture,
            cu.gdd_maturite_cj,
            f.id_horizon,
            h.label AS label_horizon,
            h.annee_debut,
            h.annee_fin,
            f.id_modele,
            COALESCE(m.nom_modele, CONCAT('Modèle ', f.id_modele)) AS nom_modele,
            f.gdd_cumul_moyen,
            f.nb_jours_gel,
            f.nb_jours_stress_th,
            f.bilan_hydrique_mm
        FROM Fact_Indicateur f
        LEFT JOIN Dim_Commune c ON c.code_insee = f.code_insee
        LEFT JOIN Dim_Culture cu ON cu.id_culture = f.id_culture
        LEFT JOIN Dim_Horizon h ON h.id_horizon = f.id_horizon
        LEFT JOIN Dim_Modele m ON m.id_modele = f.id_modele
        WHERE f.id_culture = %s
    """
    params = [id_culture]

    if code_insee:
        sql += " AND f.code_insee = %s"
        params.append(str(code_insee))

    sql += " ORDER BY f.id_horizon, f.id_modele, f.code_insee"

    cnx = connecter_bdd()
    try:
        with cnx.cursor(dictionary=True) as cur:
            cur.execute(sql, tuple(params))
            lignes = cur.fetchall()
    finally:
        cnx.close()

    if not lignes:
        return None, None

    df = pd.DataFrame(lignes)
    df["code_insee"] = df["code_insee"].astype(str)
    for col in ("gdd_cumul_moyen", "nb_jours_gel", "nb_jours_stress_th", "bilan_hydrique_mm"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    seuil_bdd = df["gdd_maturite_cj"].dropna().iloc[0] if "gdd_maturite_cj" in df and df["gdd_maturite_cj"].notna().any() else None
    seuil_mat = float(seuil_bdd) if seuil_bdd is not None else SEUILS_MATURITE_DEFAUT.get(id_culture, 1500.0)

    infos_culture = {
        "nom": str(df["nom_culture"].iloc[0]),
        "seuil_maturite": seuil_mat,
    }
    return df, infos_culture


def _label_horizon_ligne(row):
    if pd.notna(row.get("annee_debut")) and pd.notna(row.get("annee_fin")):
        return f"{int(row['annee_debut'])}-{int(row['annee_fin'])}"
    if row.get("label_horizon"):
        return str(row["label_horizon"])
    h = int(row["id_horizon"])
    if h in HORIZONS_DEFAUT:
        return f"{HORIZONS_DEFAUT[h][0]}-{HORIZONS_DEFAUT[h][1]}"
    return f"Horizon {h}"


def _formater_commune_df(df, code_insee=None):
    if code_insee:
        sous = df[df["code_insee"] == str(code_insee)]
        if not sous.empty:
            return str(sous["nom_commune"].iloc[0])
        return str(code_insee)
    return "Toutes communes"


def _calculer_limites_y(valeurs, seuil=None):
    toutes = list(valeurs)
    if seuil is not None:
        toutes.append(seuil)

    vmin, vmax = min(toutes), max(toutes)
    if vmin == vmax:
        marge = abs(vmin) * 0.15 if vmin != 0 else 5.0
        return vmin - marge, vmax + marge

    marge = (vmax - vmin) * 0.18
    return vmin - marge, vmax + marge


def _tracer_axe(ax, df, col_indicateur, infos_culture, code_insee, inclure_commune_titre=True):
    cfg = INDICATEURS[col_indicateur]
    couleurs = ["#2e86de", "#10ac84", "#ff9f43", "#5f27cd"]

    df_plot = df.copy()
    df_plot["label_h"] = df_plot.apply(_label_horizon_ligne, axis=1)

    ordre_horizons = (
        df_plot[["id_horizon", "label_h"]]
        .drop_duplicates()
        .sort_values("id_horizon")["label_h"]
        .tolist()
    )

    multi_communes = code_insee is None and df_plot["code_insee"].nunique() > 1

    for idx, ((code, nom_comm, mod), grp) in enumerate(
        df_plot.groupby(["code_insee", "nom_commune", "nom_modele"])
    ):
        grp_trie = grp.sort_values("id_horizon")
        x_vals = grp_trie["label_h"].tolist()
        y_vals = grp_trie[col_indicateur].tolist()

        comm_fmt = str(nom_comm)
        etiquette = f"{mod} ({comm_fmt})" if multi_communes else str(mod)
        couleur = couleurs[idx % len(couleurs)]

        ax.plot(x_vals, y_vals, marker="o", linewidth=2.2, markersize=7, color=couleur, label=etiquette, zorder=3)
        for x, y in zip(x_vals, y_vals):
            ax.annotate(
                f"{y:.1f}",
                (x, y),
                textcoords="offset points",
                xytext=(0, 8),
                ha="center",
                fontweight="bold",
                fontsize=9,
                color=couleur,
            )

    seuil_val = None
    if cfg["seuil_type"] == "maturite":
        seuil_val = infos_culture["seuil_maturite"]
        ax.axhline(
            seuil_val,
            color="#ee5253",
            linestyle="--",
            linewidth=1.8,
            zorder=2,
            label=f"Seuil maturité ({seuil_val:.0f} {cfg['unite']})",
        )
    elif cfg["seuil_type"] == "equilibre":
        seuil_val = 0.0
        ax.axhline(
            seuil_val,
            color="#ee5253",
            linestyle="--",
            linewidth=1.8,
            zorder=2,
            label="Équilibre hydrique (0 mm)",
        )
    elif cfg["seuil_type"] == "zero":
        seuil_val = 0.0
        ax.axhline(
            seuil_val,
            color="#ee5253",
            linestyle="--",
            linewidth=1.5,
            zorder=2,
            label="Référence (0 j)",
        )

    ax.set_xticks(range(len(ordre_horizons)))
    ax.set_xticklabels(ordre_horizons)
    if inclure_commune_titre:
        titre_commune = (
            f"Commune {_formater_commune_df(df_plot, code_insee)}"
            if code_insee
            else "Toutes communes"
        )
        ax.set_title(f"{cfg['titre']} — {infos_culture['nom']}\n({titre_commune})")
    else:
        ax.set_title(cfg["titre"])
    ax.set_xlabel("Horizon climatique")
    ax.set_ylabel(cfg["ylabel"])

    ymin, ymax = _calculer_limites_y(df_plot[col_indicateur].tolist(), seuil_val)
    ax.set_ylim(ymin, ymax)
    ax.grid(True, linestyle=":", alpha=0.6, zorder=0)
    ax.legend()


def tracer_tous_indicateurs(id_culture, code_insee=None):
    df, infos_culture = charger_donnees_completes(id_culture, code_insee)
    if df is None:
        print("Aucune donnée trouvée en base pour cette sélection.")
        return

    fig, axes = plt.subplots(2, 2, figsize=(14, 9))
    axes = axes.flatten()

    for ax, col_indicateur in zip(axes, INDICATEURS.keys()):
        _tracer_axe(ax, df, col_indicateur, infos_culture, code_insee, inclure_commune_titre=False)

    titre_commune = f"Commune {_formater_commune_df(df, code_insee)}" if code_insee else "Toutes communes"
    fig.suptitle(
        f"Indicateurs climatiques — {infos_culture['nom']} ({titre_commune})",
        fontsize=14,
        fontweight="bold",
    )
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    plt.show()
    plt.close(fig)


def tracer_evolution(id_culture, code_insee=None, indicateur="gdd_cumul_moyen"):
    if indicateur not in INDICATEURS:
        print(f"Indicateur inconnu '{indicateur}'. Choix : {list(INDICATEURS.keys())}")
        return

    df, infos_culture = charger_donnees_completes(id_culture, code_insee)
    if df is None:
        print("Aucune donnée trouvée en base pour cette sélection.")
        return

    fig, ax = plt.subplots(figsize=(8, 4.8))
    _tracer_axe(ax, df, indicateur, infos_culture, code_insee)
    plt.tight_layout()
    plt.show()
    plt.close(fig)


if __name__ == "__main__":
    id_cult = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    commune = sys.argv[2] if len(sys.argv) > 2 else "21231"
    choix = sys.argv[3] if len(sys.argv) > 3 else "tous"

    if choix == "tous":
        tracer_tous_indicateurs(id_culture=id_cult, code_insee=commune)
    else:
        tracer_evolution(id_culture=id_cult, code_insee=commune, indicateur=choix)