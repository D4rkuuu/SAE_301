import os
import mysql.connector
from dotenv import load_dotenv

load_dotenv()


def get_db_connection():
    """Ouvre une connexion MySQL à partir des variables d'environnement."""
    return mysql.connector.connect(
        host=os.environ.get("DB_HOST"),
        user=os.environ.get("DB_USER"),
        password=os.environ.get("DB_PASSWORD"),
        database=os.environ.get("DB_NAME"),
        charset="utf8mb4",
    )


def charger_referentiels() -> tuple[dict, dict, dict]:
    """Charge Dim_Commune, Dim_Culture et Dim_Horizon pour alimenter le formulaire."""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT code_insee, nom, latitude, longitude "
            "FROM Dim_Commune ORDER BY nom"
        )
        communes = {}
        for row in cursor.fetchall():
            code = str(row["code_insee"])
            row["code_insee"] = code
            row["latitude"] = float(row["latitude"])
            row["longitude"] = float(row["longitude"])
            communes[code] = row

        cursor.execute(
            "SELECT id_culture, nom, gdd_maturite_cj, seuil_gel_c, besoin_eau_mm, seuil_stress_c "
            "FROM Dim_Culture ORDER BY id_culture"
        )
        cultures = {}
        for row in cursor.fetchall():
            id_c = int(row["id_culture"])
            row["id_culture"] = id_c
            cultures[id_c] = row

        cursor.execute(
            "SELECT id_horizon, label, annee_debut, annee_fin "
            "FROM Dim_Horizon ORDER BY annee_debut"
        )
        horizons = {}
        for row in cursor.fetchall():
            id_h = int(row["id_horizon"])
            row["id_horizon"] = id_h
            row["libelle_ihm"] = f"{row['annee_debut']} - {row['annee_fin']}"
            horizons[id_h] = row

        return communes, cultures, horizons
    finally:
        cursor.close()
        conn.close()


def lire_faits(code_insee: str, id_culture: int, id_horizon: int) -> list[dict]:
    """Lit les résultats des 2 modèles dans Fact_Indicateur (sans filtrer sur id_session)."""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT m.nom_modele, f.nb_jours_gel, f.gdd_cumul_moyen,
                   f.nb_jours_stress_th, f.bilan_hydrique_mm, f.verdict
            FROM Fact_Indicateur f
            JOIN Dim_Modele m ON f.id_modele = m.id_modele
            WHERE f.code_insee = %s AND f.id_culture = %s AND f.id_horizon = %s
            ORDER BY m.id_modele
            """,
            (code_insee, id_culture, id_horizon),
        )
        lignes = cursor.fetchall()
        for row in lignes:
            row["gdd_cumul_moyen"] = float(row["gdd_cumul_moyen"])
            row["nb_jours_gel"] = float(row["nb_jours_gel"])
            row["nb_jours_stress_th"] = float(row["nb_jours_stress_th"])
            row["bilan_hydrique_mm"] = float(row["bilan_hydrique_mm"])
        return lignes
    finally:
        cursor.close()
        conn.close()


def enregistrer_faits(resultats: list[dict], id_session: str) -> None:
    """Insère ou met à jour les 2 lignes dans Fact_Indicateur (clé UNIQUE sans id_session)."""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("SELECT id_modele, nom_modele FROM Dim_Modele")
        map_modeles = {
            str(row["nom_modele"]): int(row["id_modele"])
            for row in cursor.fetchall()
        }

        sql = """
            INSERT INTO Fact_Indicateur (
                code_insee, id_culture, id_horizon, id_modele, id_session,
                gdd_cumul_moyen, nb_jours_gel, nb_jours_stress_th,
                bilan_hydrique_mm, verdict
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                id_session = VALUES(id_session),
                gdd_cumul_moyen = VALUES(gdd_cumul_moyen),
                nb_jours_gel = VALUES(nb_jours_gel),
                nb_jours_stress_th = VALUES(nb_jours_stress_th),
                bilan_hydrique_mm = VALUES(bilan_hydrique_mm),
                verdict = VALUES(verdict)
        """

        for res in resultats:
            meta = res["metadonnees_jointure"]
            ind = res["indicateurs_calcules"]
            id_modele = map_modeles[meta["nom_modele"]]
            cursor.execute(
                sql,
                (
                    meta["code_insee"],
                    meta["id_culture"],
                    meta["id_horizon"],
                    id_modele,
                    id_session,
                    ind["gdd_cumul_moyen"],
                    ind["nb_jours_gel"],
                    ind["nb_jours_stress_th"],
                    ind["bilan_hydrique_mm"],
                    res["verdict"],
                ),
            )
        conn.commit()
    finally:
        cursor.close()
        conn.close()