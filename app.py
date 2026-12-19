import os
import uuid
from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, session, url_for
import mysql.connector

from controllers.api_client import get_weather_series
from models.db import charger_referentiels, enregistrer_faits, lire_faits
from models.indicateurs import calculer_objet

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'cle-dev-locale-a-remplacer')
application = app

PRIORITE_VERDICT = {'VIABLE': 0, 'A_RISQUE': 1, 'NON_VIABLE': 2}
LABELS_VERDICT = {
    'VIABLE': ('Culture viable', 'VIABLE'),
    'A_RISQUE': ('Culture à risque', 'À RISQUE'),
    'NON_VIABLE': ('Culture non viable', 'NON VIABLE'),
}


def synthetiser_modeles(lignes_bdd: list[dict]) -> dict:
    """Agrège les 2 lignes relues depuis Fact_Indicateur : moyenne, marge ±|v1-v2|/2 et verdict."""
    m1, m2 = lignes_bdd[0], lignes_bdd[1]

    def stats(cle: str) -> dict:
        v1, v2 = m1[cle], m2[cle]
        return {
            'moyenne': round((v1 + v2) / 2.0, 1),
            'marge': round(abs(v1 - v2) / 2.0, 1),
        }

    v1_verdict = m1['verdict']
    v2_verdict = m2['verdict']
    verdict_global = max([v1_verdict, v2_verdict], key=lambda v: PRIORITE_VERDICT.get(v, 1))
    titre, badge = LABELS_VERDICT.get(verdict_global, ('Culture à risque', 'À RISQUE'))

    verdicts_par_modele = {row['nom_modele']: row['verdict'] for row in lignes_bdd}

    return {
        'verdict_code': verdict_global,
        'verdict_titre': titre,
        'verdict_badge': badge,
        'divergence': v1_verdict != v2_verdict,
        'verdict_mri': verdicts_par_modele.get('MRI_AGCM3_2_S', v1_verdict),
        'verdict_ec': verdicts_par_modele.get('EC_Earth3P_HR', v2_verdict),
        'gel': stats('nb_jours_gel'),
        'gdd': stats('gdd_cumul_moyen'),
        'stress': stats('nb_jours_stress_th'),
        'bilan': stats('bilan_hydrique_mm'),
    }


def construire_payload_chartjs(
    lignes_bdd: list[dict],
    culture: dict,
    horizons: dict,
    id_horizon_courant: int,
) -> dict:
    """Prépare les séries multi-modèles par horizon pour Chart.js."""
    horizons_ordonnes = []
    horizon_labels = {}

    for row in lignes_bdd:
        h_id = row.get('id_horizon', id_horizon_courant)
        if h_id not in horizon_labels:
            horizons_ordonnes.append(h_id)
            h_meta = horizons.get(h_id, {})
            horizon_labels[h_id] = (
                row.get('label_horizon')
                or h_meta.get('label')
                or h_meta.get('libelle_ihm')
                or f"Horizon {h_id}"
            )

    modeles = sorted({row['nom_modele'] for row in lignes_bdd if row.get('nom_modele')})
    palette = [
        {'border': '#2e86de', 'bg': 'rgba(46, 134, 222, 0.15)'},
        {'border': '#10ac84', 'bg': 'rgba(16, 172, 132, 0.15)'},
        {'border': '#ff9f43', 'bg': 'rgba(255, 159, 67, 0.15)'},
    ]

    index_map = {
        (row['nom_modele'], row.get('id_horizon', id_horizon_courant)): row
        for row in lignes_bdd
    }

    def serie_pour_indicateur(champ: str) -> list[dict]:
        datasets = []
        for idx, mod in enumerate(modeles):
            couleurs = palette[idx % len(palette)]
            data = [
                index_map[(mod, h_id)].get(champ)
                if (mod, h_id) in index_map
                else None
                for h_id in horizons_ordonnes
            ]
            datasets.append({
                'label': mod,
                'data': data,
                'borderColor': couleurs['border'],
                'backgroundColor': couleurs['bg'],
                'tension': 0.25,
                'pointRadius': 4,
            })
        return datasets

    seuil_gdd = culture.get('gdd_maturite_cj')
    if seuil_gdd is None:
        seuil_gdd = 1500

    return {
        'labels': [horizon_labels[h_id] for h_id in horizons_ordonnes],
        'seuils': {
            'gdd': seuil_gdd,
            'gel': 0,
            'stress': 0,
            'bilan': 0,
        },
        'series': {
            'gdd': serie_pour_indicateur('gdd_cumul_moyen'),
            'gel': serie_pour_indicateur('nb_jours_gel'),
            'stress': serie_pour_indicateur('nb_jours_stress_th'),
            'bilan': serie_pour_indicateur('bilan_hydrique_mm'),
        },
    }
@app.route('/', methods=['GET', 'POST'])
def home():
    if 'id_session' not in session:
        session['id_session'] = str(uuid.uuid4())

    communes, cultures, horizons = charger_referentiels()

    selection = {
        'code_insee': '21231' if '21231' in communes else next(iter(communes)),
        'id_culture': 1 if 1 in cultures else next(iter(cultures)),
        'id_horizon': 3 if 3 in horizons else next(iter(horizons)),
    }
    synthese = None
    contexte = None
    erreur = None
    chart_payload = None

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

            if not erreur and (code_insee not in communes or id_culture not in cultures or id_horizon not in horizons):
                erreur = "Sélection inconnue : veuillez utiliser les choix proposés dans le formulaire."

            if not erreur:
                selection = {
                    'code_insee': code_insee,
                    'id_culture': id_culture,
                    'id_horizon': id_horizon,
                }
                commune = communes[code_insee]
                culture = cultures[id_culture]
                horizon = horizons[id_horizon]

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
                        enregistrer_faits(resultats, session['id_session'])
                        lignes_bdd = lire_faits(code_insee, id_culture, id_horizon)

                        if len(lignes_bdd) < 2:
                            erreur = "Impossible de relire les résultats enregistrés en base de données."
                        else:
                            synthese = synthetiser_modeles(lignes_bdd)
                            contexte = {
                                'commune': commune,
                                'culture': culture,
                                'horizon': horizon,
                            }
                            try:
                                chart_payload = construire_payload_chartjs(
                                    lignes_bdd=lignes_bdd,
                                    culture=culture,
                                    horizons=horizons,
                                    id_horizon_courant=id_horizon,
                                )
                            except Exception as e:
                                app.logger.warning("Impossible de préparer le payload Chart.js : %s", e)
                    except (ValueError, KeyError):
                        erreur = "Les données reçues sont invalides pour calculer les indicateurs agronomiques."
                    except mysql.connector.Error as e:
                        print(f"Erreur MySQL : {e}")
                        erreur = "Erreur lors de l'enregistrement ou de la lecture en base de données."

    return render_template(
        'index.html',
        communes=communes,
        cultures=cultures,
        horizons=horizons,
        selection=selection,
        synthese=synthese,
        contexte=contexte,
        erreur=erreur,
        chart_payload=chart_payload,
    )


@app.route('/mentions-legales')
def mentions_legales():
    return render_template('mentions_legales.html')


@app.route('/effacer-session', methods=['POST'])
def effacer_session():
    session.clear()
    flash("Votre session a bien été supprimée.")
    return redirect(url_for('mentions_legales'))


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