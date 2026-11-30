import os
import uuid
from flask import Flask, render_template, request, session

from controllers.api_client import get_weather_series
from models.indicateurs import calculer_objet

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'cle-dev-locale-a-remplacer')
application = app

# Référentiels temporaires (remplacés par MySQL dès que DATA peuple les dimensions)
COMMUNES = {
    '21231': {'nom': 'Dijon', 'latitude': 47.32, 'longitude': 5.04},
    '67482': {'nom': 'Strasbourg', 'latitude': 48.5734, 'longitude': 7.7521},
    '59350': {'nom': 'Lille', 'latitude': 50.6292, 'longitude': 3.0573},
    '35238': {'nom': 'Rennes', 'latitude': 48.1173, 'longitude': -1.6778},
}

CULTURES = {
    1: {'nom': 'Blé tendre (hiver)', 'gdd_maturite_cj': 2150, 'seuil_gel_c': -4, 'besoin_eau_mm': 450, 'seuil_stress_c': 30},
    2: {'nom': 'Colza (hiver)', 'gdd_maturite_cj': 2200, 'seuil_gel_c': -4, 'besoin_eau_mm': 450, 'seuil_stress_c': 27},
    3: {'nom': 'Maïs grain', 'gdd_maturite_cj': 1600, 'seuil_gel_c': 0, 'besoin_eau_mm': 550, 'seuil_stress_c': 35},
    4: {'nom': 'Pomme de terre', 'gdd_maturite_cj': 1500, 'seuil_gel_c': -1, 'besoin_eau_mm': 600, 'seuil_stress_c': 28},
    5: {'nom': 'Vigne (raisin de cuve)', 'gdd_maturite_cj': 1300, 'seuil_gel_c': -2, 'besoin_eau_mm': 400, 'seuil_stress_c': 35},
}

HORIZONS = {
    1: {'label': '2020-2029', 'libelle_ihm': '2020 - 2029 (Actuel)', 'annee_debut': 2020, 'annee_fin': 2029},
    2: {'label': '2030-2039', 'libelle_ihm': '2030 - 2039 (Horizon 2030)', 'annee_debut': 2030, 'annee_fin': 2039},
    3: {'label': '2040-2049', 'libelle_ihm': '2040 - 2049 (Horizon 2040)', 'annee_debut': 2040, 'annee_fin': 2049},
}

PRIORITE_VERDICT = {'VIABLE': 0, 'A_RISQUE': 1, 'NON_VIABLE': 2}
LABELS_VERDICT = {
    'VIABLE': ('Culture viable', 'VIABLE'),
    'A_RISQUE': ('Culture à risque', 'À RISQUE'),
    'NON_VIABLE': ('Culture non viable', 'NON VIABLE'),
}


def synthetiser_modeles(resultats: list[dict]) -> dict:
    """Agrège les 2 modèles : moyenne, marge ±|v1-v2|/2 et verdict par précaution."""
    ind1 = resultats[0]['indicateurs_calcules']
    ind2 = resultats[1]['indicateurs_calcules']

    def stats(cle: str) -> dict:
        v1, v2 = ind1[cle], ind2[cle]
        return {
            'moyenne': round((v1 + v2) / 2.0, 1),
            'marge': round(abs(v1 - v2) / 2.0, 1),
        }

    v1_verdict = resultats[0]['verdict']
    v2_verdict = resultats[1]['verdict']
    verdict_global = max([v1_verdict, v2_verdict], key=lambda v: PRIORITE_VERDICT.get(v, 1))
    titre, badge = LABELS_VERDICT.get(verdict_global, ('Culture à risque', 'À RISQUE'))

    return {
        'verdict_code': verdict_global,
        'verdict_titre': titre,
        'verdict_badge': badge,
        'divergence': v1_verdict != v2_verdict,
        'verdict_mri': v1_verdict,
        'verdict_ec': v2_verdict,
        'gel': stats('nb_jours_gel'),
        'gdd': stats('gdd_cumul_moyen'),
        'stress': stats('nb_jours_stress_th'),
        'bilan': stats('bilan_hydrique_mm'),
    }


@app.route('/', methods=['GET', 'POST'])
def home():
    if 'id_session' not in session:
        session['id_session'] = str(uuid.uuid4())

    selection = {'code_insee': '21231', 'id_culture': 1, 'id_horizon': 3}
    synthese = None
    contexte = None
    erreur = None

    if request.method == 'POST':
        code_insee = (request.form.get('code_insee') or '').strip()
        raw_culture = (request.form.get('id_culture') or '').strip()
        raw_horizon = (request.form.get('id_horizon') or '').strip()

        if not code_insee or not raw_culture or not raw_horizon:
            erreur = "Formulaire incomplet : veuillez choisir une commune, une culture et un horizon."
        else:
            try:
                id_culture = int(raw_culture)
                id_horizon = int(raw_horizon)
            except ValueError:
                erreur = "Paramètres invalides : les valeurs sélectionnées sont incorrectes."
                id_culture = id_horizon = None

            if not erreur and (code_insee not in COMMUNES or id_culture not in CULTURES or id_horizon not in HORIZONS):
                erreur = "Sélection inconnue : veuillez utiliser les choix proposés dans le formulaire."

            if not erreur:
                selection = {
                    'code_insee': code_insee,
                    'id_culture': id_culture,
                    'id_horizon': id_horizon,
                }
                commune = COMMUNES[code_insee]
                culture = CULTURES[id_culture]
                horizon = HORIZONS[id_horizon]

                start_date = f"{horizon['annee_debut'] - 1}-08-01"
                end_date = f"{horizon['annee_fin']}-12-31"

                try:
                    payloads = get_weather_series(
                        lat=commune['latitude'],
                        lon=commune['longitude'],
                        start_date=start_date,
                        end_date=end_date,
                        code_insee=code_insee,
                        nom_commune=commune['nom'],
                        id_culture=id_culture,
                        id_horizon=id_horizon,
                        horizon=horizon['label'],
                        id_session=session['id_session'],
                    )
                except ValueError:
                    payloads = []
                    erreur = "Coordonnées GPS invalides pour la commune sélectionnée."

                if not erreur and len(payloads) < 2:
                    erreur = "Les données climatiques Open-Meteo sont indisponibles ou incomplètes. Réessayez dans quelques instants."

                if not erreur:
                    try:
                        resultats = [
                            calculer_objet(obj, id_fait=idx)
                            for idx, obj in enumerate(payloads, start=1)
                        ]
                        synthese = synthetiser_modeles(resultats)
                        contexte = {
                            'commune': commune,
                            'culture': culture,
                            'horizon': horizon,
                        }
                    except (ValueError, KeyError):
                        erreur = "Les données reçues sont invalides pour calculer les indicateurs agronomiques."

    return render_template(
        'index.html',
        communes=COMMUNES,
        cultures=CULTURES,
        horizons=HORIZONS,
        selection=selection,
        synthese=synthese,
        contexte=contexte,
        erreur=erreur,
    )


@app.route('/mentions-legales')
def mentions_legales():
    return render_template('mentions_legales.html')


@app.errorhandler(404)
def page_non_trouvee(e):
    return render_template(
        'erreur.html',
        code=404,
        titre='Page introuvable',
        message="La page demandée n'existe pas ou a été déplacée."
    ), 404


@app.errorhandler(500)
def erreur_serveur(e):
    return render_template(
        'erreur.html',
        code=500,
        titre='Erreur interne du serveur',
        message="Une erreur inattendue est survenue lors du traitement de votre demande. Réessayez dans quelques instants."
    ), 500


if __name__ == '__main__':
    app.run(debug=True)