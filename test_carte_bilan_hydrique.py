"""
Script de test : génère une carte de France pour UN indicateur agro-climatique.

Principe :
  - une commune = un cercle placé à ses coordonnées (longitude / latitude) ;
  - la COULEUR DE REMPLISSAGE du cercle représente la valeur de l'indicateur ;
  - la COULEUR DU CONTOUR représente le verdict agronomique
    (VIABLE / A_RISQUE / NON_VIABLE) ;
  - un fond de carte (départements) est affiché si le GeoJSON est disponible.

Usage :
    python <ce_script>.py --culture 1 --horizon 3 --modele EC_Earth3P_HR
"""
from __future__ import annotations  # permet les annotations de type modernes (ex. "Path | None")

import argparse                      # lecture des arguments en ligne de commande
from pathlib import Path             # manipulation de chemins de fichiers
from typing import Any               # type générique pour les dictionnaires

import matplotlib.colors as mcolors  # normalisation des valeurs -> couleurs
import matplotlib.patches as mpatches  # objets graphiques (légende)
import matplotlib.pyplot as plt      # tracé de la figure
import requests                      # téléchargement du GeoJSON

from models.db import charger_referentiels, get_db_connection  # accès base de données
from models.indicateurs import CULTURES as REF_CULTURES        # référentiel des cultures {id: {...}}
from models.indicateurs import HORIZONS as REF_HORIZONS        # référentiel des horizons {id: (année début, année fin)}

# ---------------------------------------------------------------------------
# PARAMÈTRES PROPRES À L'INDICATEUR (seule partie qui change d'un script à l'autre)
# ---------------------------------------------------------------------------
INDICATEUR = "bilan_hydrique_mm"                 # colonne de Fact_Indicateur à cartographier
LABEL_INDICATEUR = "Bilan hydrique Hargreaves (mm)"  # libellé affiché (titre + barre de couleurs)
CMAP_NAME = "BrBG"                    # palette matplotlib (divergente brun -> vert)
REVERSE_CMAP = False                   # False : brun = déficit, vert = excédent

# Couleur du contour du cercle selon le verdict agronomique.
# None et "" couvrent le cas d'un verdict absent ou vide en base.
CONTOUR_VERDICT = {
    "VIABLE": "#15803d",      # vert
    "A_RISQUE": "#c2410c",    # orange
    "NON_VIABLE": "#991b1b",  # rouge foncé
    None: "#475569",          # gris : pas de verdict
    "": "#475569",
}

# Fond de carte : départements français (fichier local, téléchargé si absent)
GEOJSON_PATH = Path("data") / "france_departements.geojson"
GEOJSON_URL = (
    "https://raw.githubusercontent.com/gregoiredavid/france-geojson/"
    "master/departements-version-simplifiee.geojson"
)


def assurer_geojson() -> Path | None:
    """Retourne le chemin du GeoJSON, en le téléchargeant au besoin.

    Retourne None en cas d'échec (pas de réseau, etc.) : la carte sera alors
    tracée sans fond, ce qui n'est pas bloquant.
    """
    if GEOJSON_PATH.exists():
        return GEOJSON_PATH
    try:
        GEOJSON_PATH.parent.mkdir(parents=True, exist_ok=True)  # crée le dossier data/
        resp = requests.get(GEOJSON_URL, timeout=15)
        resp.raise_for_status()                                  # lève une erreur si HTTP != 2xx
        GEOJSON_PATH.write_bytes(resp.content)
        return GEOJSON_PATH
    except Exception:
        return None


def charger_faits_modele(id_culture: int, id_horizon: int, nom_modele: str) -> dict[str, dict[str, Any]]:
    """Charge depuis la base les indicateurs de toutes les communes pour
    une culture, un horizon temporel et un modèle climatique donnés.

    Retourne un dictionnaire {code_insee: ligne_de_résultat}.
    """
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)  # chaque ligne est renvoyée sous forme de dict
    try:
        # Table de faits jointe aux dimensions commune et modèle.
        # Les paramètres %s sont liés par le driver (protection contre l'injection SQL).
        cursor.execute(
            """
            SELECT
                c.code_insee,
                c.nom AS commune_nom,
                c.latitude,
                c.longitude,
                m.nom_modele,
                f.gdd_cumul_moyen,
                f.nb_jours_gel,
                f.nb_jours_stress_th,
                f.bilan_hydrique_mm,
                f.verdict
            FROM Fact_Indicateur f
            JOIN Dim_Commune c ON f.code_insee = c.code_insee
            JOIN Dim_Modele m ON f.id_modele = m.id_modele
            WHERE f.id_culture = %s AND f.id_horizon = %s AND m.nom_modele = %s
            """,
            (id_culture, id_horizon, nom_modele),
        )
        par_insee: dict[str, dict[str, Any]] = {}
        for r in cursor.fetchall():
            code = str(r["code_insee"])        # clé en str pour correspondre à celles des communes
            val = r.get(INDICATEUR)
            # Conversion en float (les DECIMAL MySQL arrivent en Decimal) ; NULL -> None
            r[INDICATEUR] = float(val) if val is not None else None
            par_insee[code] = r
        return par_insee
    finally:
        # Fermeture systématique, même en cas d'erreur
        cursor.close()
        conn.close()


def tracer_carte(
    communes: dict[str, dict[str, Any]],
    faits_par_insee: dict[str, dict[str, Any]],
    id_culture: int,
    id_horizon: int,
    nom_modele: str,
    sortie: Path,
) -> None:
    """Dessine la carte et l'enregistre dans le fichier `sortie` (PNG)."""
    cult = REF_CULTURES[id_culture]            # infos de la culture (nom, ...)
    an_debut, an_fin = REF_HORIZONS[id_horizon]  # bornes de la période pour le titre

    # --- 1. Échelle de couleurs -------------------------------------------
    # Valeurs disponibles (on ignore les communes sans fait ou à NULL)
    vals = [
        faits_par_insee[c][INDICATEUR]
        for c in communes
        if c in faits_par_insee and faits_par_insee[c].get(INDICATEUR) is not None
    ]
    vmin = min(vals) if vals else 0.0
    vmax = max(vals) if vals else 1.0
    if vmin == vmax:
        vmax = vmin + 1.0  # évite une échelle de largeur nulle (division par zéro)

    # Palette ; le suffixe "_r" inverse le sens des couleurs
    cmap_id = CMAP_NAME + ("_r" if REVERSE_CMAP else "")
    cmap = plt.get_cmap(cmap_id)
    # Bilan hydrique : si les valeurs sont à la fois < 0 et > 0, l'échelle est centrée sur 0
    if vmin < 0 < vmax:
        norm = mcolors.TwoSlopeNorm(vmin=vmin, vcenter=0.0, vmax=vmax)
    else:
        norm = mcolors.Normalize(vmin=vmin, vmax=vmax)

    # --- 2. Figure : carte à gauche, légende à droite ---------------------
    fig = plt.figure(figsize=(13.2, 8.5), dpi=150)
    gs = fig.add_gridspec(1, 2, width_ratios=[3.2, 1.45], wspace=0.14)
    ax_map = fig.add_subplot(gs[0])
    ax_leg = fig.add_subplot(gs[1])
    ax_leg.axis("off")  # la zone de droite ne contient que la légende, pas d'axes

    # Emprise géographique : France métropolitaine + Corse (degrés lon/lat)
    ax_map.set_xlim(-5.5, 9.8)
    ax_map.set_ylim(41.2, 51.4)
    ax_map.set_facecolor("#eef5fb")  # fond bleu très clair (mer)

    # --- 3. Fond de carte des départements --------------------------------
    geojson = assurer_geojson()
    if geojson and geojson.exists():
        try:
            import geopandas as gpd  # import tardif : dépendance optionnelle

            gdf = gpd.read_file(geojson)
            gdf.plot(ax=ax_map, color="#ffffff", edgecolor="#64748b", linewidth=0.55, zorder=1)
        except Exception:
            pass  # sans geopandas ou en cas d'erreur, on trace sans fond

    # Décalage des étiquettes par ville : (dx, dy en degrés, alignement du texte).
    # Sert à éviter que les étiquettes se chevauchent ou masquent les cercles.
    OFFSETS_VILLES: dict[str, tuple[float, float, str]] = {
        "Lille": (0.55, 0.45, "left"),
        "Rennes": (-0.60, 0.55, "right"),
        "Strasbourg": (0.60, 0.25, "left"),
        "Dijon": (0.60, 0.35, "left"),
        "Clermont-Ferrand": (-0.65, 0.75, "right"),
        "Lyon": (0.65, 0.75, "left"),
        "Briançon": (0.65, 0.15, "left"),
        "Bordeaux": (-0.65, 0.45, "right"),
        "Toulouse": (-0.65, -0.85, "right"),
        "Montpellier": (0.45, -1.05, "left"),
        "Avignon": (1.15, -0.35, "left"),
    }

    # Normalisation définitive : pour le bilan hydrique, si les valeurs sont à la
    # fois négatives et positives, on centre l'échelle sur 0 (déficit / excédent).
    # Pour les autres indicateurs : échelle linéaire classique.
    # (Redéfinit `norm` : doublon avec le bloc du début, sans effet de bord.)
    if INDICATEUR == "bilan_hydrique_mm" and vmin < 0 < vmax:
        norm = mcolors.TwoSlopeNorm(vmin=vmin, vcenter=0.0, vmax=vmax)
    else:
        norm = mcolors.Normalize(vmin=vmin, vmax=vmax)

    # --- 4. Tracé commune par commune -------------------------------------
    for code, c in communes.items():
        lat, lon = float(c["latitude"]), float(c["longitude"])
        nom = str(c["nom"])
        fait = faits_par_insee.get(str(code))        # None si la commune n'a pas de ligne en base
        val = fait.get(INDICATEUR) if fait else None
        verd = fait.get("verdict") if fait else None

        if val is not None:
            couleur_remplissage = cmap(norm(val))                      # valeur -> couleur
            couleur_bord = CONTOUR_VERDICT.get(verd, "#0f172a")        # verdict inconnu -> quasi noir
            alpha_zone = 0.65
        else:
            # Pas de donnée : cercle gris, plus transparent
            couleur_remplissage = "#cbd5e1"
            couleur_bord = "#475569"
            alpha_zone = 0.35

        # Cercle conservé tel quel
        # (rayon en degrés : il sera légèrement déformé selon le ratio d'aspect de la carte)
        zone = plt.Circle(
            (lon, lat),
            radius=0.45,
            facecolor=couleur_remplissage,
            edgecolor=couleur_bord,
            linewidth=4.0,
            alpha=alpha_zone,
            zorder=2,
        )
        ax_map.add_patch(zone)
        # Point central marquant l'emplacement exact de la commune
        ax_map.scatter(lon, lat, s=42, color=couleur_remplissage, edgecolors="#0f172a", linewidths=0.8, zorder=3)

        # Texte de l'étiquette : nom + valeur arrondie à 1 décimale (ou N/A)
        etiq = f"{nom} ({val:.1f})" if val is not None else f"{nom} (N/A)"
        # Décalage spécifique à la ville, sinon décalage par défaut
        dx, dy, ha = OFFSETS_VILLES.get(nom, (0.55, 0.25, "left"))

        # Titre de la carte.
        # Remarque : appelé à chaque tour de boucle, il est simplement réécrit
        # à l'identique ; le placer après la boucle serait plus propre.
        ax_map.set_title(
            f"{cult['nom']} ({an_debut}-{an_fin}) — {nom_modele}\n"
            f"Nuances : {LABEL_INDICATEUR} | Contour : verdict agronomique",
            fontsize=11.5,
            fontweight="bold",
            pad=10,
        )

        # Étiquette reliée au point par un trait fin
        ax_map.annotate(
            etiq,
            xy=(lon, lat),                    # point visé
            xytext=(lon + dx, lat + dy),      # position du texte
            ha=ha,
            va="center",
            fontsize=7.6,
            fontweight="bold",
            color="#0f172a",
            bbox=dict(                        # cadre blanc semi-transparent derrière le texte
                boxstyle="round,pad=0.18",
                facecolor="#ffffff",
                edgecolor="#cbd5e1",
                alpha=0.88,
                linewidth=0.6,
            ),
            arrowprops=dict(                  # trait de liaison (sans pointe : arrowstyle="-")
                arrowstyle="-",
                color="#475569",
                lw=0.7,
                shrinkA=0,
                shrinkB=6,
            ),
            zorder=5,                         # au-dessus des cercles
        )

    # --- 5. Barre de couleurs (échelle de l'indicateur) -------------------
    if vals:
        sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
        sm.set_array([])  # requis par matplotlib pour une ScalarMappable sans image
        cbar = fig.colorbar(sm, ax=ax_map, orientation="horizontal", fraction=0.042, pad=0.10)
        cbar.set_label(LABEL_INDICATEUR, fontsize=9)

    # --- 6. Légende des contours (verdicts) -------------------------------
    handles = [
        mpatches.Patch(facecolor="#e2e8f0", edgecolor="#15803d", linewidth=2.2, label="Contour VIABLE"),
        mpatches.Patch(facecolor="#e2e8f0", edgecolor="#c2410c", linewidth=2.2, label="Contour A_RISQUE"),
        mpatches.Patch(facecolor="#e2e8f0", edgecolor="#991b1b", linewidth=2.2, label="Contour NON_VIABLE"),
        mpatches.Patch(facecolor="#cbd5e1", edgecolor="#475569", linewidth=1.2, label="Sans fait / NULL"),
    ]
    ax_leg.legend(handles=handles, loc="upper left", title="Verdict (bordure)", fontsize=8.5, title_fontsize=9.5)

    # --- 7. Export ---------------------------------------------------------
    fig.savefig(sortie, bbox_inches="tight")  # bbox_inches="tight" : rogne les marges inutiles
    plt.close(fig)                            # libère la mémoire
    print(f"[OK] {sortie} ({len(vals)}/{len(communes)} communes avec valeur)")


def main() -> None:
    """Point d'entrée : lit les arguments, charge les données, trace la carte."""
    parser = argparse.ArgumentParser(description=f"Test carte : {INDICATEUR}")
    parser.add_argument("--culture", type=int, default=1)                    # id de la culture
    parser.add_argument("--horizon", type=int, default=3)                    # id de l'horizon temporel
    parser.add_argument("--modele", type=str, default="EC_Earth3P_HR")       # modèle climatique
    parser.add_argument("--sortie", type=str, default=None)                  # chemin du PNG (optionnel)
    args = parser.parse_args()

    # On ne garde que le 1er élément du triplet renvoyé : le dict des communes
    communes, _, _ = charger_referentiels()
    faits = charger_faits_modele(args.culture, args.horizon, args.modele)

    # Contrôle qualité : signale les communes sans ligne en base ou à valeur NULL
    for code, c in communes.items():
        f = faits.get(str(code))
        if not f:
            print(f"[MANQUANT] {c['nom']} ({code}) : aucune ligne en base")
        elif f.get(INDICATEUR) is None:
            print(f"[NULL]     {c['nom']} ({code}) : {INDICATEUR} est NULL")

    # Nom de fichier par défaut : carte_<modèle>_<indicateur>.png
    out_path = Path(args.sortie) if args.sortie else Path(f"carte_{args.modele}_{INDICATEUR}.png")
    tracer_carte(communes, faits, args.culture, args.horizon, args.modele, out_path)


if __name__ == "__main__":
    main()
