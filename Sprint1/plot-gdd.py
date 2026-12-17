import importlib.util
import os
import sys

import matplotlib.pyplot as plt
import pandas as pd

# Importation dynamique du module métier sans matplotlib
CHEMIN_MODULE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test-indicateurs-gdd.py")
spec = importlib.util.spec_from_file_location("indicateurs_gdd", CHEMIN_MODULE)
ind = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ind)

# Seuils de maturité (°C·j) utilisés uniquement pour le repère visuel du graphique
SEUILS_MATURITE = {
    1: 2150.0,  # Blé tendre (hiver)
    2: 2200.0,  # Colza (hiver)
    3: 1600.0,  # Maïs grain
    4: 1500.0,  # Pomme de terre
    5: 1300.0,  # Vigne (cuve)
}


def tracer_evolution(id_culture, code_insee=None):
    """Affiche le graphique d'évolution du GDD depuis la BDD (usage local uniquement)."""
    lignes_bdd = ind.charger_donnees_culture(id_culture, code_insee)
    if not lignes_bdd:
        print("Aucune donnée trouvée en base pour cette culture.")
        return

    cult = ind.CULTURES[id_culture]
    seuil_mat = SEUILS_MATURITE[id_culture]

    df_res = pd.DataFrame([
        {
            "Commune": l["code_insee"],
            "id_horizon": l["id_horizon"],
            "Modèle": ind.MODELES_INV.get(l["id_modele"], f"Modèle {l['id_modele']}"),
            "GDD": float(l["gdd_cumul_moyen"]),
        }
        for l in lignes_bdd
    ])

    horizons_presents = sorted(df_res["id_horizon"].unique())
    labels_horizons = [f"{ind.HORIZONS[h][0]}-{ind.HORIZONS[h][1]}" for h in horizons_presents]

    fig, ax = plt.subplots(figsize=(8, 4.8))
    couleurs = ["#2e86de", "#10ac84", "#ff9f43", "#5f27cd"]

    for idx, ((comm, mod), grp) in enumerate(df_res.groupby(["Commune", "Modèle"])):
        grp_trie = grp.sort_values("id_horizon")
        x_vals = [f"{ind.HORIZONS[h][0]}-{ind.HORIZONS[h][1]}" for h in grp_trie["id_horizon"]]
        y_vals = grp_trie["GDD"].tolist()

        etiquette = f"{mod} ({comm})" if code_insee is None and df_res["Commune"].nunique() > 1 else mod
        couleur = couleurs[idx % len(couleurs)]

        ax.plot(x_vals, y_vals, marker="o", linewidth=2.2, markersize=7, color=couleur, label=etiquette, zorder=3)
        for x, y in zip(x_vals, y_vals):
            ax.annotate(f"{y:.1f}", (x, y), textcoords="offset points", xytext=(0, 8),
                        ha="center", fontweight="bold", fontsize=9, color=couleur)

    # Ligne horizontale pour le seuil de maturité
    ax.axhline(seuil_mat, color="#ee5253", linestyle="--", linewidth=1.8, zorder=2,
               label=f"Seuil maturité ({seuil_mat:.0f} °C·j)")

    ax.set_xticks(range(len(labels_horizons)))
    ax.set_xticklabels(labels_horizons)
    titre_commune = f"Commune {code_insee}" if code_insee else "Toutes communes"
    ax.set_title(f"Évolution du GDD cumulé moyen — {cult['nom']}\n({titre_commune})")
    ax.set_xlabel("Horizon climatique")
    ax.set_ylabel("GDD cumulé moyen (°C·j)")

    toutes_valeurs = df_res["GDD"].tolist() + [seuil_mat]
    ax.set_ylim(min(toutes_valeurs) * 0.85, max(toutes_valeurs) * 1.12)
    ax.grid(True, linestyle=":", alpha=0.6, zorder=0)
    ax.legend()

    plt.tight_layout()
    plt.show()
    plt.close(fig)


if __name__ == "__main__":
    id_cult = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    commune = sys.argv[2] if len(sys.argv) > 2 else "21231"
    tracer_evolution(id_culture=id_cult, code_insee=commune)