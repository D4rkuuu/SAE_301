from __future__ import annotations

import io
import os
import uuid
from typing import Any

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import requests
from flask import Blueprint, Response, render_template, request

from controllers.api_client import MODELES as API_MODELES
from controllers.api_client import get_weather_series
from models.db import charger_referentiels, get_db_connection
from models.indicateurs import CULTURES as REF_CULTURES
from models.indicateurs import HORIZONS as REF_HORIZONS
from models.indicateurs import calculer_objet, verdict as calculer_verdict

carte_bp = Blueprint("carte", __name__)

COULEURS_VERDICT = {
    "VIABLE": "#1a9850",
    "A_RISQUE": "#fdae61",
    "NON_VIABLE": "#d73027",
    "SANS_DONNEE": "#95a5a6",
}


def _recuperer_faits_carte(
    id_culture: int,
    id_horizon: int,
    nom_modele: str | None = None,
) -> list[dict[str, Any]]:
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        sql = """
            SELECT
                c.code_insee,
                c.nom AS commune_nom,
                c.latitude,
                c.longitude,
                m.id_modele,
                m.nom_modele,
                f.id_session,
                f.gdd_cumul_moyen,
                f.nb_jours_gel,
                f.nb_jours_stress_th,
                f.bilan_hydrique_mm,
                f.verdict
            FROM Fact_Indicateur f
            JOIN Dim_Commune c ON f.code_insee = c.code_insee
            JOIN Dim_Modele m ON f.id_modele = m.id_modele
            WHERE f.id_culture = %s
            AND f.id_horizon = %s
            ORDER BY c.nom, m.id_modele;
        """
        params: list[Any] = [id_culture, id_horizon]
        if nom_modele:
            sql += " AND m.nom_modele = %s"
            params.append(nom_modele)
        sql += " ORDER BY c.nom"

        cursor.execute(sql, tuple(params))
        rows = cursor.fetchall()
        for r in rows:
            r["latitude"] = float(r["latitude"])
            r["longitude"] = float(r["longitude"])
            r["gdd_cumul_moyen"] = float(r["gdd_cumul_moyen"])
            r["nb_jours_gel"] = float(r["nb_jours_gel"])
            r["nb_jours_stress_th"] = float(r["nb_jours_stress_th"])
            r["bilan_hydrique_mm"] = float(r["bilan_hydrique_mm"])
        return rows
    finally:
        cursor.close()
        conn.close()


def synchroniser_cache_open_meteo(
    commune: dict[str, Any],
    id_culture: int,
    id_horizon: int,
    id_session: str | None = None,
) -> list[dict[str, Any]]:
    """
    Appelle api_client.get_weather_series() (avec cache 24h) puis calcule les faits
    via indicateurs.calculer_objet() sans toucher à la BDD directement.
    """
    an_debut, an_fin = REF_HORIZONS[id_horizon]
    series = get_weather_series(
        lat=float(commune["latitude"]),
        lon=float(commune["longitude"]),
        start_date=f"{an_debut - 1}-08-01",
        end_date=f"{an_fin}-12-31",
        code_insee=str(commune["code_insee"]),
        nom_commune=str(commune["nom"]),
        id_culture=id_culture,
        id_horizon=id_horizon,
        horizon=f"{an_debut}-{an_fin}",
        id_session=id_session or str(uuid.uuid4()),
    )
    faits_calcules = []
    for idx, obj in enumerate(series, start=1):
        try:
            res = calculer_objet(obj, id_fait=idx)
            mj = res["metadonnees_jointure"]
            ind = res["indicateurs_calcules"]
            faits_calcules.append(
                {
                    "code_insee": mj["code_insee"],
                    "commune_nom": commune["nom"],
                    "latitude": float(commune["latitude"]),
                    "longitude": float(commune["longitude"]),
                    "nom_modele": mj["nom_modele"],
                    "gdd_cumul_moyen": ind["gdd_cumul_moyen"],
                    "nb_jours_gel": ind["nb_jours_gel"],
                    "nb_jours_stress_th": ind["nb_jours_stress_th"],
                    "bilan_hydrique_mm": ind["bilan_hydrique_mm"],
                    "verdict": res["verdict"],
                }
            )
        except ValueError:
            continue
    return faits_calcules


def generer_carte_png(
    communes_ref: dict[str, dict[str, Any]],
    faits: list[dict[str, Any]],
    id_culture: int,
    id_horizon: int,
    indicateur: str = "gdd_cumul_moyen",
    nom_modele: str | None = None,
) -> bytes:
    cult_ref = REF_CULTURES[id_culture]
    an_debut, an_fin = REF_HORIZONS[id_horizon]

    fig = plt.figure(figsize=(13, 8.4), dpi=150)
    gs = fig.add_gridspec(1, 2, width_ratios=[3.2, 1.5], wspace=0.08)

    ax_map = fig.add_subplot(gs[0])
    ax_leg = fig.add_subplot(gs[1])
    ax_leg.axis("off")

    ax_map.set_xlim(-5.5, 9.8)
    ax_map.set_ylim(41.2, 51.3)
    ax_map.set_facecolor("#eef5fb")

    geojson_path = os.path.join("data", "france_departements.geojson")
    if os.path.exists(geojson_path):
        try:
            import geopandas as gpd

            gdf = gpd.read_file(geojson_path)
            gdf.plot(ax=ax_map, color="#f8fafc", edgecolor="#64748b", linewidth=0.6)
        except Exception:
            pass

    faits_par_insee: dict[str, dict[str, Any]] = {}
    for f in faits:
        code = str(f["code_insee"])
        if nom_modele is None or code not in faits_par_insee:
            faits_par_insee[code] = f

    valeurs = []
    for code, c in communes_ref.items():
        lat = float(c["latitude"])
        lon = float(c["longitude"])
        fait = faits_par_insee.get(str(code))

        if fait is not None:
            verd = fait.get("verdict") or calculer_verdict(
                fait["gdd_cumul_moyen"],
                fait["nb_jours_gel"],
                fait["nb_jours_stress_th"],
                fait["bilan_hydrique_mm"],
                id_culture,
            )
            couleur = COULEURS_VERDICT.get(verd, "#95a5a6")
            valeurs.append(float(fait.get(indicateur, 0.0)))
        else:
            couleur = COULEURS_VERDICT["SANS_DONNEE"]

        zone = plt.Circle(
            (lon, lat),
            radius=0.55,
            facecolor=couleur,
            edgecolor="#1e293b",
            linewidth=0.8,
            alpha=0.42,
            zorder=2,
        )
        ax_map.add_patch(zone)
        ax_map.scatter(lon, lat, s=50, c=couleur, edgecolors="#0f172a", linewidths=0.8, zorder=3)
        ax_map.text(lon + 0.14, lat + 0.08, c["nom"], fontsize=8.3, fontweight="bold", zorder=4)

    titre_modele = nom_modele or "Tous modèles"
    ax_map.set_title(
        f"Carte agronomique — {cult_ref['nom']} ({an_debut}-{an_fin})\n"
        f"Modèle : {titre_modele} | Indicateur : {indicateur}",
        fontsize=11.5,
        fontweight="bold",
        pad=10,
    )
    ax_map.set_xlabel("Longitude (°E)")
    ax_map.set_ylabel("Latitude (°N)")
    ax_map.grid(True, linestyle="--", alpha=0.35)


    # Légende verdicts + seuils exacts de indicateurs.py
    patches = [
        mpatches.Patch(facecolor=COULEURS_VERDICT["VIABLE"], edgecolor="#1e293b", label="VIABLE"),
        mpatches.Patch(facecolor=COULEURS_VERDICT["A_RISQUE"], edgecolor="#1e293b", label="A_RISQUE"),
        mpatches.Patch(facecolor=COULEURS_VERDICT["NON_VIABLE"], edgecolor="#1e293b", label="NON_VIABLE"),
        mpatches.Patch(facecolor=COULEURS_VERDICT["SANS_DONNEE"], edgecolor="#1e293b", label="Pas de données"),
    ]
    ax_leg.legend(handles=patches, loc="upper left", title="Verdict agronomique", fontsize=8.5, title_fontsize=9.5)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


@carte_bp.route("/carte", methods=["GET"])
def page_carte():
    _, cultures_db, horizons_db = charger_referentiels()
    id_culture = int(request.args.get("id_culture", next(iter(REF_CULTURES.keys()))))
    id_horizon = int(request.args.get("id_horizon", next(iter(REF_HORIZONS.keys()))))
    indicateur = request.args.get("indicateur", "gdd_cumul_moyen")
    nom_modele = request.args.get("modele") or None

    return render_template(
        "carte.html",
        cultures=cultures_db,
        horizons=horizons_db,
        modeles=API_MODELES,
        id_culture=id_culture,
        id_horizon=id_horizon,
        indicateur=indicateur,
        nom_modele=nom_modele,
    )


@carte_bp.route("/api/carte.png", methods=["GET"])
def api_carte_png():
    communes, _, _ = charger_referentiels()
    id_culture = int(request.args.get("id_culture", next(iter(REF_CULTURES.keys()))))
    id_horizon = int(request.args.get("id_horizon", next(iter(REF_HORIZONS.keys()))))
    indicateur = request.args.get("indicateur", "gdd_cumul_moyen")
    nom_modele = request.args.get("modele") or None

    faits = _recuperer_faits_carte(id_culture, id_horizon, nom_modele=nom_modele)

    # Fallback optionnel (uniquement si demandé explicitement par ?fallback_cache=1)
    if not faits and request.args.get("fallback_cache") == "1":
        for c in communes.values():
            try:
                faits.extend(synchroniser_cache_open_meteo(c, id_culture, id_horizon))
            except requests.exceptions.RequestException:
                continue

    png_bytes = generer_carte_png(
        communes_ref=communes,
        faits=faits,
        id_culture=id_culture,
        id_horizon=id_horizon,
        indicateur=indicateur,
        nom_modele=nom_modele,
    )
    return Response(png_bytes, mimetype="image/png")