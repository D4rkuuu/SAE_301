"""
Contrôleur Flask : carte agronomique de France.

Deux routes sont exposées :
  - GET /carte          : page HTML (template carte.html) avec les filtres
                          (culture, horizon, indicateur, modèle) ;
  - GET /api/carte.png  : image PNG de la carte, utilisée par la page ci-dessus.

Sur la carte, chaque commune est un cercle dont la couleur indique le VERDICT
agronomique (VIABLE / A_RISQUE / NON_VIABLE / pas de données).
"""
from __future__ import annotations  # annotations de type modernes (ex. "str | None")

import io                 # buffer mémoire pour fabriquer le PNG sans fichier
import os                 # test d'existence du fichier GeoJSON
import uuid               # identifiant de session aléatoire
from typing import Any

import matplotlib.patches as mpatches  # éléments de légende
import matplotlib.pyplot as plt        # tracé de la carte
import requests                        # pour intercepter les erreurs réseau (fallback)
from flask import Blueprint, Response, render_template, request

from controllers.api_client import MODELES as API_MODELES            # liste des modèles climatiques
from controllers.api_client import get_weather_series                # séries météo (Open-Meteo, cache 24 h)
from models.db import charger_referentiels, get_db_connection        # accès base de données
from models.indicateurs import CULTURES as REF_CULTURES              # référentiel des cultures
from models.indicateurs import HORIZONS as REF_HORIZONS              # référentiel des horizons (début, fin)
from models.indicateurs import calculer_objet, verdict as calculer_verdict  # calcul des indicateurs / du verdict

# Blueprint Flask : regroupe les routes de la carte (à enregistrer dans l'application)
carte_bp = Blueprint("carte", __name__)

# Couleur de remplissage des cercles selon le verdict
COULEURS_VERDICT = {
    "VIABLE": "#1a9850",       # vert
    "A_RISQUE": "#fdae61",     # orange
    "NON_VIABLE": "#d73027",   # rouge
    "SANS_DONNEE": "#95a5a6",  # gris : commune sans résultat
}


def _recuperer_faits_carte(
    id_culture: int,
    id_horizon: int,
    nom_modele: str | None = None,
) -> list[dict[str, Any]]:
    """Lit en base les indicateurs de toutes les communes pour une culture
    et un horizon donnés, éventuellement filtrés sur un seul modèle climatique.

    Retourne une liste de dictionnaires (une ligne par commune et par modèle).
    """
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)  # chaque ligne est un dict {colonne: valeur}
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
        # Filtre optionnel sur un modèle précis.
        # ATTENTION : la requête de base se termine déjà par "ORDER BY ...;".
        # Ajouter ensuite " AND m.nom_modele = %s" produit un SQL invalide
        # (un AND ne peut pas suivre un ORDER BY) : le filtre par modèle échouera.
        # Il faudrait insérer ce AND avant le ORDER BY.
        if nom_modele:
            sql += " AND m.nom_modele = %s"
            params.append(nom_modele)
        sql += " ORDER BY c.nom"

        cursor.execute(sql, tuple(params))  # paramètres liés par le driver (anti injection SQL)
        rows = cursor.fetchall()
        # Conversion des DECIMAL MySQL en float pour pouvoir les utiliser avec matplotlib.
        # Si une de ces colonnes vaut NULL, float(None) lèvera une TypeError.
        for r in rows:
            r["latitude"] = float(r["latitude"])
            r["longitude"] = float(r["longitude"])
            r["gdd_cumul_moyen"] = float(r["gdd_cumul_moyen"])
            r["nb_jours_gel"] = float(r["nb_jours_gel"])
            r["nb_jours_stress_th"] = float(r["nb_jours_stress_th"])
            r["bilan_hydrique_mm"] = float(r["bilan_hydrique_mm"])
        return rows
    finally:
        # Fermeture systématique de la connexion, même en cas d'erreur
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
    # Récupère les séries météo (une par modèle climatique) de la commune.
    # La période démarre le 1er août de l'année précédant l'horizon, sans doute
    # pour couvrir un cycle cultural complet à cheval sur deux années.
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
        id_session=id_session or str(uuid.uuid4()),  # nouvel identifiant si aucun n'est fourni
    )
    faits_calcules = []
    for idx, obj in enumerate(series, start=1):
        try:
            # Calcul des indicateurs agronomiques et du verdict pour cette série
            res = calculer_objet(obj, id_fait=idx)
            mj = res["metadonnees_jointure"]   # métadonnées (code INSEE, modèle...)
            ind = res["indicateurs_calcules"]  # valeurs des indicateurs
            # On met le résultat au même format que les lignes issues de la base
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
            continue  # série invalide (données manquantes, etc.) : on l'ignore
    return faits_calcules


def generer_carte_png(
    communes_ref: dict[str, dict[str, Any]],
    faits: list[dict[str, Any]],
    id_culture: int,
    id_horizon: int,
    indicateur: str = "gdd_cumul_moyen",
    nom_modele: str | None = None,
) -> bytes:
    """Dessine la carte et retourne l'image PNG sous forme d'octets.

    communes_ref : toutes les communes à placer sur la carte ;
    faits        : résultats d'indicateurs disponibles (base ou calculés à la volée) ;
    indicateur   : nom de l'indicateur ; ici il n'apparaît que dans le titre
                   (la couleur ne dépend que du verdict).
    """
    cult_ref = REF_CULTURES[id_culture]
    an_debut, an_fin = REF_HORIZONS[id_horizon]

    # --- Figure : carte à gauche, zone de légende à droite ---
    fig = plt.figure(figsize=(13, 8.4), dpi=150)
    gs = fig.add_gridspec(1, 2, width_ratios=[3.2, 1.5], wspace=0.08)

    ax_map = fig.add_subplot(gs[0])
    ax_leg = fig.add_subplot(gs[1])
    ax_leg.axis("off")  # la zone de droite ne contient que la légende

    # Emprise : France métropolitaine + Corse (degrés lon/lat)
    ax_map.set_xlim(-5.5, 9.8)
    ax_map.set_ylim(41.2, 51.3)
    ax_map.set_facecolor("#eef5fb")  # bleu très clair (mer)

    # --- Fond de carte des départements (facultatif) ---
    geojson_path = os.path.join("data", "france_departements.geojson")
    if os.path.exists(geojson_path):
        try:
            import geopandas as gpd  # import tardif : dépendance optionnelle

            gdf = gpd.read_file(geojson_path)
            gdf.plot(ax=ax_map, color="#f8fafc", edgecolor="#64748b", linewidth=0.6)
        except Exception:
            pass  # sans geopandas ou en cas d'erreur, on trace sans fond

    # --- Indexation des faits par code INSEE ---
    # Une commune peut avoir plusieurs lignes (une par modèle climatique).
    #  - modèle précisé    : la dernière ligne rencontrée écrase les précédentes ;
    #  - aucun modèle      : on garde la PREMIÈRE ligne rencontrée (pas de moyenne).
    faits_par_insee: dict[str, dict[str, Any]] = {}
    for f in faits:
        code = str(f["code_insee"])
        if nom_modele is None or code not in faits_par_insee:
            faits_par_insee[code] = f

    # --- Tracé commune par commune ---
    valeurs = []  # collecte des valeurs de l'indicateur (non utilisée ensuite pour l'instant)
    for code, c in communes_ref.items():
        lat = float(c["latitude"])
        lon = float(c["longitude"])
        fait = faits_par_insee.get(str(code))  # None si la commune n'a pas de résultat

        if fait is not None:
            # Verdict stocké ; s'il est vide, on le recalcule avec les 4 indicateurs
            verd = fait.get("verdict") or calculer_verdict(
                fait["gdd_cumul_moyen"],
                fait["nb_jours_gel"],
                fait["nb_jours_stress_th"],
                fait["bilan_hydrique_mm"],
                id_culture,
            )
            couleur = COULEURS_VERDICT.get(verd, "#95a5a6")  # verdict inconnu -> gris
            valeurs.append(float(fait.get(indicateur, 0.0)))
        else:
            couleur = COULEURS_VERDICT["SANS_DONNEE"]

        # Grand cercle translucide = zone d'influence de la commune
        zone = plt.Circle(
            (lon, lat),
            radius=0.55,        # rayon en degrés (peut paraître légèrement ovale à l'écran)
            facecolor=couleur,
            edgecolor="#1e293b",
            linewidth=0.8,
            alpha=0.42,
            zorder=2,
        )
        ax_map.add_patch(zone)
        # Point central marquant l'emplacement exact de la commune
        ax_map.scatter(lon, lat, s=50, c=couleur, edgecolors="#0f172a", linewidths=0.8, zorder=3)
        # Nom de la commune, légèrement décalé en haut à droite du point
        ax_map.text(lon + 0.14, lat + 0.08, c["nom"], fontsize=8.3, fontweight="bold", zorder=4)

    # --- Titre, axes et grille ---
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


    # --- Légende des verdicts ---
    # Légende verdicts + seuils exacts de indicateurs.py
    patches = [
        mpatches.Patch(facecolor=COULEURS_VERDICT["VIABLE"], edgecolor="#1e293b", label="VIABLE"),
        mpatches.Patch(facecolor=COULEURS_VERDICT["A_RISQUE"], edgecolor="#1e293b", label="A_RISQUE"),
        mpatches.Patch(facecolor=COULEURS_VERDICT["NON_VIABLE"], edgecolor="#1e293b", label="NON_VIABLE"),
        mpatches.Patch(facecolor=COULEURS_VERDICT["SANS_DONNEE"], edgecolor="#1e293b", label="Pas de données"),
    ]
    ax_leg.legend(handles=patches, loc="upper left", title="Verdict agronomique", fontsize=8.5, title_fontsize=9.5)

    # --- Export en mémoire ---
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")  # "tight" : rogne les marges inutiles
    plt.close(fig)  # libère la mémoire (important sur un serveur web)
    buf.seek(0)
    return buf.getvalue()


@carte_bp.route("/carte", methods=["GET"])
def page_carte():
    """Page HTML de la carte : affiche les filtres et l'image /api/carte.png."""
    # On ne garde que les cultures et horizons issus de la base (pour les listes déroulantes)
    _, cultures_db, horizons_db = charger_referentiels()
    # Paramètres d'URL ; par défaut : première culture, premier horizon, indicateur GDD
    id_culture = int(request.args.get("id_culture", next(iter(REF_CULTURES.keys()))))
    id_horizon = int(request.args.get("id_horizon", next(iter(REF_HORIZONS.keys()))))
    indicateur = request.args.get("indicateur", "gdd_cumul_moyen")
    nom_modele = request.args.get("modele") or None  # chaîne vide -> None (tous modèles)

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
    """Retourne directement l'image PNG de la carte (mêmes paramètres d'URL que /carte)."""
    communes, _, _ = charger_referentiels()  # on ne garde que le dict des communes
    id_culture = int(request.args.get("id_culture", next(iter(REF_CULTURES.keys()))))
    id_horizon = int(request.args.get("id_horizon", next(iter(REF_HORIZONS.keys()))))
    indicateur = request.args.get("indicateur", "gdd_cumul_moyen")
    nom_modele = request.args.get("modele") or None

    faits = _recuperer_faits_carte(id_culture, id_horizon, nom_modele=nom_modele)

    # Fallback optionnel (uniquement si demandé explicitement par ?fallback_cache=1)
    # Si la base est vide, on calcule les faits commune par commune depuis l'API météo.
    if not faits and request.args.get("fallback_cache") == "1":
        for c in communes.values():
            try:
                faits.extend(synchroniser_cache_open_meteo(c, id_culture, id_horizon))
            except requests.exceptions.RequestException:
                continue  # erreur réseau sur une commune : on passe à la suivante

    png_bytes = generer_carte_png(
        communes_ref=communes,
        faits=faits,
        id_culture=id_culture,
        id_horizon=id_horizon,
        indicateur=indicateur,
        nom_modele=nom_modele,
    )
    return Response(png_bytes, mimetype="image/png")