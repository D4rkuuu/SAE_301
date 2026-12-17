import json
import os
from controllers.api_client import get_weather_series


def main():
    print("Récupération des données climatiques d'exemple...")

    formatted_data = get_weather_series(
        lat=47.32,
        lon=5.04,
        start_date="2039-08-01",
        end_date="2049-12-31",
        code_insee="21231",
        nom_commune="Dijon",
        id_culture=5,
        id_horizon=3,
        horizon="2040-2049",
        id_session="sample-dijon-5-3",
    )

    os.makedirs("data", exist_ok=True)
    output_path = "data/series-exemple.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(formatted_data, f, indent=2, ensure_ascii=False)

    print(f"Fichier généré avec succès dans '{output_path}' !")
    print("2 fichiers <hash>.json créés/utilisés dans data/cache/ (1 par modèle).")


if __name__ == "__main__":
    main()