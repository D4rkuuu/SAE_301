import os
import mysql.connector
from dotenv import load_dotenv

load_dotenv()

CHAMPS_INDICATEURS = (
    "gdd_cumul_moyen",
    "nb_jours_gel",
    "nb_jours_stress_th",
    "bilan_hydrique_mm",
)


def get_db_connection():
    """Ouvre une connexion MySQL à partir des variables d'environnement."""
    return mysql.connector.connect(
        host=os.environ.get("DB_HOST"),
        user=os.environ.get("DB_USER"),
        password=os.environ.get("DB_PASSWORD"),
        database=os.environ.get("DB_NAME"),
        charset="utf8mb4",
    )


def _convertir_indicateurs_float(lignes: list[dict]) -> list[dict]:
    """Convertit en float les colonnes Decimal MySQL sans planter sur d'éventuels NULL."""
    for row in lignes:
        for champ in CHAMPS_INDICATEURS:
            if row.get(champ) is not None:
                row[champ] = float(row[champ])
    return lignes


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
            for champ in ("gdd_maturite_cj", "seuil_gel_c", "besoin_eau_mm", "seuil_stress_c"):
                if row.get(champ) is not None:
                    row[champ] = float(row[champ])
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
            SELECT f.id_horizon, m.nom_modele, f.nb_jours_gel, f.gdd_cumul_moyen,
                   f.nb_jours_stress_th, f.bilan_hydrique_mm, f.verdict
            FROM Fact_Indicateur f
            JOIN Dim_Modele m ON f.id_modele = m.id_modele
            WHERE f.code_insee = %s AND f.id_culture = %s AND f.id_horizon = %s
            ORDER BY m.id_modele
            """,
            (str(code_insee), int(id_culture), int(id_horizon)),
        )
        return _convertir_indicateurs_float(cursor.fetchall())
    finally:
        cursor.close()
        conn.close()


def lire_faits_evolution(code_insee: str, id_culture: int) -> list[dict]:
    """Lit tous les horizons enregistrés dans Fact_Indicateur pour tracer les courbes d'évolution."""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT f.code_insee, f.id_culture, f.id_horizon,
                   h.label AS label_horizon, f.id_modele, m.nom_modele,
                   f.nb_jours_gel, f.gdd_cumul_moyen,
                   f.nb_jours_stress_th, f.bilan_hydrique_mm, f.verdict
            FROM Fact_Indicateur f
            JOIN Dim_Horizon h ON f.id_horizon = h.id_horizon
            JOIN Dim_Modele m ON f.id_modele = m.id_modele
            WHERE f.code_insee = %s AND f.id_culture = %s
            ORDER BY h.annee_debut ASC, m.id_modele ASC
            """,
            (str(code_insee), int(id_culture)),
        )
        return _convertir_indicateurs_float(cursor.fetchall())
    finally:
        cursor.close()
        conn.close()


def lire_faits_carte(id_culture: int) -> list[dict]:
    """Lit tous les faits enregistrés (toutes communes et tous horizons) pour une culture donnée."""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT f.code_insee, f.id_horizon, m.nom_modele,
                   f.nb_jours_gel, f.gdd_cumul_moyen,
                   f.nb_jours_stress_th, f.bilan_hydrique_mm, f.verdict
            FROM Fact_Indicateur f
            JOIN Dim_Horizon h ON f.id_horizon = h.id_horizon
            JOIN Dim_Modele m ON f.id_modele = m.id_modele
            WHERE f.id_culture = %s
            ORDER BY h.annee_debut ASC, f.code_insee ASC, m.id_modele ASC
            """,
            (int(id_culture),),
        )
        lignes = _convertir_indicateurs_float(cursor.fetchall())
        for row in lignes:
            row["code_insee"] = str(row["code_insee"])
            row["id_horizon"] = int(row["id_horizon"])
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


def anonymiser_session(id_session: str) -> None:
    """Remplace l'identifiant de session par 'anonyme' dans Fact_Indicateur (RGPD)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "UPDATE Fact_Indicateur SET id_session = 'anonyme' WHERE id_session = %s",
            (str(id_session),),
        )
        conn.commit()
    finally:
        cursor.close()
        conn.close()