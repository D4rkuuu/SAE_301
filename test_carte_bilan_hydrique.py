from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import matplotlib.colors as mcolors
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import requests

from models.db import charger_referentiels, get_db_connection
from models.indicateurs import CULTURES as REF_CULTURES
from models.indicateurs import HORIZONS as REF_HORIZONS

INDICATEUR = "bilan_hydrique_mm"
LABEL_INDICATEUR = "Bilan hydrique Hargreaves (mm)"
CMAP_NAME = "BrBG"
REVERSE_CMAP = False

CONTOUR_VERDICT = {
    "VIABLE": "#15803d",
    "A_RISQUE": "#c2410c",
    "NON_VIABLE": "#991b1b",
    None: "#475569",
    "": "#475569",
}

GEOJSON_PATH = Path("data") / "france_departements.geojson"
GEOJSON_URL = (
    "https://raw.githubusercontent.com/gregoiredavid/france-geojson/"
    "master/departements-version-simplifiee.geojson"
)


def assurer_geojson() -> Path | None:
    if GEOJSON_PATH.exists():
        return GEOJSON_PATH
    try:
        GEOJSON_PATH.parent.mkdir(parents=True, exist_ok=True)
        resp = requests.get(GEOJSON_URL, timeout=15)
        resp.raise_for_status()
        GEOJSON_PATH.write_bytes(resp.content)
        return GEOJSON_PATH
    except Exception:
        return None


def charger_faits_modele(id_culture: int, id_horizon: int, nom_modele: str) -> dict[str, dict[str, Any]]:
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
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
            code = str(r["code_insee"])
            val = r.get(INDICATEUR)
            r[INDICATEUR] = float(val) if val is not None else None
            par_insee[code] = r
        return par_insee
    finally:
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
    cult = REF_CULTURES[id_culture]
    an_debut, an_fin = REF_HORIZONS[id_horizon]

    vals = [
        faits_par_insee[c][INDICATEUR]
        for c in communes
        if c in faits_par_insee and faits_par_insee[c].get(INDICATEUR) is not None
    ]
    vmin = min(vals) if vals else 0.0
    vmax = max(vals) if vals else 1.0
    if vmin == vmax:
        vmax = vmin + 1.0

    cmap_id = CMAP_NAME + ("_r" if REVERSE_CMAP else "")
    cmap = plt.get_cmap(cmap_id)
    if vmin < 0 < vmax:
        norm = mcolors.TwoSlopeNorm(vmin=vmin, vcenter=0.0, vmax=vmax)
    else:
        norm = mcolors.Normalize(vmin=vmin, vmax=vmax)

    fig = plt.figure(figsize=(13.2, 8.5), dpi=150)
    gs = fig.add_gridspec(1, 2, width_ratios=[3.2, 1.45], wspace=0.14)
    ax_map = fig.add_subplot(gs[0])
    ax_leg = fig.add_subplot(gs[1])
    ax_leg.axis("off")

    ax_map.set_xlim(-5.5, 9.8)
    ax_map.set_ylim(41.2, 51.4)
    ax_map.set_facecolor("#eef5fb")

    geojson = assurer_geojson()
    if geojson and geojson.exists():
        try:
            import geopandas as gpd

            gdf = gpd.read_file(geojson)
            gdf.plot(ax=ax_map, color="#ffffff", edgecolor="#64748b", linewidth=0.55, zorder=1)
        except Exception:
            pass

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

    if INDICATEUR == "bilan_hydrique_mm" and vmin < 0 < vmax:
        norm = mcolors.TwoSlopeNorm(vmin=vmin, vcenter=0.0, vmax=vmax)
    else:
        norm = mcolors.Normalize(vmin=vmin, vmax=vmax)

    for code, c in communes.items():
        lat, lon = float(c["latitude"]), float(c["longitude"])
        nom = str(c["nom"])
        fait = faits_par_insee.get(str(code))
        val = fait.get(INDICATEUR) if fait else None
        verd = fait.get("verdict") if fait else None

        if val is not None:
            couleur_remplissage = cmap(norm(val))
            couleur_bord = CONTOUR_VERDICT.get(verd, "#0f172a")
            alpha_zone = 0.65
        else:
            couleur_remplissage = "#cbd5e1"
            couleur_bord = "#475569"
            alpha_zone = 0.35

        # Cercle conservé tel quel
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
        ax_map.scatter(lon, lat, s=42, color=couleur_remplissage, edgecolors="#0f172a", linewidths=0.8, zorder=3)

        etiq = f"{nom} ({val:.1f})" if val is not None else f"{nom} (N/A)"
        dx, dy, ha = OFFSETS_VILLES.get(nom, (0.55, 0.25, "left"))

        ax_map.set_title(
            f"{cult['nom']} ({an_debut}-{an_fin}) — {nom_modele}\n"
            f"Nuances : {LABEL_INDICATEUR} | Contour : verdict agronomique",
            fontsize=11.5,
            fontweight="bold",
            pad=10,
        )

        ax_map.annotate(
            etiq,
            xy=(lon, lat),
            xytext=(lon + dx, lat + dy),
            ha=ha,
            va="center",
            fontsize=7.6,
            fontweight="bold",
            color="#0f172a",
            bbox=dict(
                boxstyle="round,pad=0.18",
                facecolor="#ffffff",
                edgecolor="#cbd5e1",
                alpha=0.88,
                linewidth=0.6,
            ),
            arrowprops=dict(
                arrowstyle="-",
                color="#475569",
                lw=0.7,
                shrinkA=0,
                shrinkB=6,
            ),
            zorder=5,
        )

    if vals:
        sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
        sm.set_array([])
        cbar = fig.colorbar(sm, ax=ax_map, orientation="horizontal", fraction=0.042, pad=0.10)
        cbar.set_label(LABEL_INDICATEUR, fontsize=9)

    handles = [
        mpatches.Patch(facecolor="#e2e8f0", edgecolor="#15803d", linewidth=2.2, label="Contour VIABLE"),
        mpatches.Patch(facecolor="#e2e8f0", edgecolor="#c2410c", linewidth=2.2, label="Contour A_RISQUE"),
        mpatches.Patch(facecolor="#e2e8f0", edgecolor="#991b1b", linewidth=2.2, label="Contour NON_VIABLE"),
        mpatches.Patch(facecolor="#cbd5e1", edgecolor="#475569", linewidth=1.2, label="Sans fait / NULL"),
    ]
    ax_leg.legend(handles=handles, loc="upper left", title="Verdict (bordure)", fontsize=8.5, title_fontsize=9.5)

    fig.savefig(sortie, bbox_inches="tight")
    plt.close(fig)
    print(f"[OK] {sortie} ({len(vals)}/{len(communes)} communes avec valeur)")


def main() -> None:
    parser = argparse.ArgumentParser(description=f"Test carte : {INDICATEUR}")
    parser.add_argument("--culture", type=int, default=1)
    parser.add_argument("--horizon", type=int, default=3)
    parser.add_argument("--modele", type=str, default="EC_Earth3P_HR")
    parser.add_argument("--sortie", type=str, default=None)
    args = parser.parse_args()

    communes, _, _ = charger_referentiels()
    faits = charger_faits_modele(args.culture, args.horizon, args.modele)

    for code, c in communes.items():
        f = faits.get(str(code))
        if not f:
            print(f"[MANQUANT] {c['nom']} ({code}) : aucune ligne en base")
        elif f.get(INDICATEUR) is None:
            print(f"[NULL]     {c['nom']} ({code}) : {INDICATEUR} est NULL")

    out_path = Path(args.sortie) if args.sortie else Path(f"carte_{args.modele}_{INDICATEUR}.png")
    tracer_carte(communes, faits, args.culture, args.horizon, args.modele, out_path)


if __name__ == "__main__":
    main()
