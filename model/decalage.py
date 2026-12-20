"""Décalage des zones de culture, calculé à partir de Fact_Indicateur (aucun appel API : c'est le rôle de DEV).

Pour chaque (commune, culture, horizon) : synthèse des 2 modèles (principe de précaution, contrat §3),
puis tendance entre le premier et le dernier horizon disponibles.
Usage : python decalage.py   -> JSON affiché dans le terminal et écrit dans directions_cultures.json  (identifiants BDD dans le .env)
"""
import json
import sys

import pandas as pd

ORDRE = {"VIABLE": 0, "A_RISQUE": 1, "NON_VIABLE": 2}
CLE = ["code_insee", "id_culture", "id_horizon"]

SQL = """
SELECT f.code_insee, c.nom AS nom, c.latitude, c.longitude, f.id_culture, cu.nom AS culture, f.id_horizon, m.nom_modele,
       f.gdd_cumul_moyen, f.nb_jours_gel, f.nb_jours_stress_th, f.bilan_hydrique_mm, f.verdict
FROM Fact_Indicateur f
JOIN Dim_Commune c  ON c.code_insee = f.code_insee
JOIN Dim_Culture cu ON cu.id_culture = f.id_culture
JOIN Dim_Modele m   ON m.id_modele = f.id_modele
"""


def verdict_global(verdicts):
    return max(verdicts, key=ORDRE.get)


def tendance(v_debut, v_fin):
    d = ORDRE[v_fin] - ORDRE[v_debut]
    return "dégradation" if d > 0 else "amélioration" if d < 0 else "stable"


def charger_faits_bdd():
    """Lit les faits avec les identifiants du .env (DB_HOST, DB_NAME, DB_USER, DB_PASSWORD)."""
    import os

    import mysql.connector
    from dotenv import load_dotenv

    load_dotenv()
    conn = mysql.connector.connect(host=os.getenv("DB_HOST"), database=os.getenv("DB_NAME"),
                                   user=os.getenv("DB_USER"), password=os.getenv("DB_PASSWORD"))
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(SQL)
        return pd.DataFrame(cur.fetchall())
    finally:
        conn.close()


def construire_grille(faits):
    """1 ligne par (commune, culture, horizon) : synthèse des modèles. Les lignes de sessions différentes
    sont dédoublonnées (même analyse = même résultat)."""
    faits = faits.drop_duplicates(subset=CLE + ["nom_modele"])
    lignes = []
    for (insee, cult, hor), g in faits.groupby(CLE):
        lignes.append({
            "code_insee": insee, "nom": g["nom"].iloc[0], "latitude": float(g["latitude"].iloc[0]),
            "longitude": float(g["longitude"].iloc[0]), "id_culture": cult, "culture": g["culture"].iloc[0],
            "id_horizon": hor, "nb_modeles": len(g),
            "verdict": verdict_global(list(g["verdict"])), "divergence": g["verdict"].nunique() > 1,
            "gdd": round(g["gdd_cumul_moyen"].mean(), 1), "gel": round(g["nb_jours_gel"].mean(), 1),
            "stress": round(g["nb_jours_stress_th"].mean(), 1), "bilan": round(g["bilan_hydrique_mm"].mean(), 1)})
    return pd.DataFrame(lignes)


def table_decalage(grille):
    """1 ligne par (commune, culture) : verdict à chaque horizon + tendance premier -> dernier horizon.
    Les couples avec un seul horizon en base ont une tendance 'incomplet'."""
    piv = grille.pivot_table(index=["code_insee", "nom", "id_culture", "culture"],
                             columns="id_horizon", values="verdict", aggfunc="first")
    piv.columns = [f"verdict_h{h}" for h in piv.columns]
    cols = list(piv.columns)
    piv = piv.reset_index()
    piv["tendance"] = [
        tendance(r[cols[0]], r[cols[-1]]) if len(cols) > 1 and pd.notna(r[cols[0]]) and pd.notna(r[cols[-1]])
        else "incomplet" for _, r in piv.iterrows()]
    return piv


def _direction(dlat_km, dlon_km, seuil_km=20):
    """Texte de direction (nord/sud/est/ouest) ; en dessous du seuil : pas de déplacement net."""
    morceaux = []
    if abs(dlat_km) >= seuil_km:
        morceaux.append("vers le nord" if dlat_km > 0 else "vers le sud")
    if abs(dlon_km) >= seuil_km:
        morceaux.append("vers l'est" if dlon_km > 0 else "vers l'ouest")
    return " et ".join(morceaux) if morceaux else "pas de déplacement net"


def analyse_directions(grille):
    """Par culture : barycentre des communes VIABLES à chaque horizon, déplacement entre premier et dernier
    horizon (km, direction), communes gagnées / perdues. Retourne une liste de dicts (prête pour le JSON).
    Fiable seulement avec des communes bien réparties."""
    import math
    hs = sorted(int(h) for h in grille["id_horizon"].unique())
    h0, h1 = hs[0], hs[-1]
    resultats = []
    for (cult, nom_cult), g in grille.groupby(["id_culture", "culture"]):
        v0 = g[(g["id_horizon"] == h0) & (g["verdict"] == "VIABLE")]
        v1 = g[(g["id_horizon"] == h1) & (g["verdict"] == "VIABLE")]
        r = {"id_culture": int(cult), "culture": nom_cult,
             "nb_communes_viables": {f"horizon_{h0}": len(v0), f"horizon_{h1}": len(v1)},
             "communes_gagnees": sorted(set(v1["nom"]) - set(v0["nom"])),
             "communes_perdues": sorted(set(v0["nom"]) - set(v1["nom"]))}
        if len(v0) and len(v1):
            dlat = (v1["latitude"].mean() - v0["latitude"].mean()) * 111.0
            dlon = (v1["longitude"].mean() - v0["longitude"].mean()) * 111.0 * math.cos(math.radians(v0["latitude"].mean()))
            r.update({"decalage_nord_km": int(round(dlat)), "decalage_est_km": int(round(dlon)),
                      "direction": _direction(dlat, dlon)})
        else:
            r.update({"decalage_nord_km": None, "decalage_est_km": None,
                      "direction": "zone viable disparue" if len(v0) else "aucune zone viable au départ"})
        resultats.append(r)
    return resultats


def main(argv):
    faits = charger_faits_bdd()
    if faits.empty:
        print("Aucun fait dans Fact_Indicateur : lancez d'abord les analyses (côté DEV).", file=sys.stderr)
        return 1
    grille = construire_grille(faits)
    nb_incomplets = int((grille["nb_modeles"] < 2).sum())
    if nb_incomplets:
        print(f"Attention : {nb_incomplets} ligne(s) avec un seul modèle en base.", file=sys.stderr)
    hs = sorted(int(h) for h in grille["id_horizon"].unique())
    dec = table_decalage(grille)
    sortie = {
        "horizons_compares": {"depart": hs[0], "arrivee": hs[-1]},
        "tendances": {k: int(v) for k, v in dec["tendance"].value_counts().items()},
        "cultures": analyse_directions(grille),
    }
    texte = json.dumps(sortie, indent=2, ensure_ascii=False)
    with open("directions_cultures.json", "w", encoding="utf-8") as f:
        f.write(texte)
    print(texte)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))