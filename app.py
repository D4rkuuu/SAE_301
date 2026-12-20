import logging
import os
import uuid
from dotenv import load_dotenv
from flask import Flask, flash, jsonify, make_response, redirect, render_template, request, session, url_for
import mysql.connector
import requests

from controllers.api_client import get_weather_series

try:
    from controllers.api_client import ApiClientError
except ImportError:
    class ApiClientError(Exception):
        def __init__(self, code: str, user_message: str, status_code: int | None = None, retryable: bool = False):
            super().__init__(user_message)
            self.code = code
            self.user_message = user_message
            self.status_code = status_code
            self.retryable = retryable

from models.db import charger_referentiels, enregistrer_faits, lire_faits

try:
    from models.db import lire_faits_evolution
except ImportError:
    lire_faits_evolution = None

try:
    from models.db import anonymiser_session
except ImportError:
    anonymiser_session = None

try:
    from models.db import lire_faits_carte
except ImportError:
    lire_faits_carte = None

from models.indicateurs import calculer_objet

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'cle-dev-locale-a-remplacer')
application = app
logger = app.logger

PRIORITE_VERDICT = {'VIABLE': 0, 'A_RISQUE': 1, 'NON_VIABLE': 2}
LABELS_VERDICT = {
    'VIABLE': ('Culture viable', 'VIABLE'),
    'A_RISQUE': ('Culture à risque', 'À RISQUE'),
    'NON_VIABLE': ('Culture non viable', 'NON VIABLE'),
}


@app.context_processor
def injecter_rgpd():
    """Expose le choix RGPD courant ('accepted', 'refused' ou None) à tous les templates."""
    return {'rgpd_consent': request.cookies.get('rgpd_consent')}


def _formater_erreur_api(exc: Exception) -> tuple[str, int]:
    """Retourne (message_utilisateur, niveau_log) sans exposer de détails internes."""
    if isinstance(exc, ApiClientError):
        niveau = logging.ERROR if exc.code in {'server_error'} else logging.WARNING
        return exc.user_message, niveau

    if isinstance(exc, requests.Timeout):
        return (
            "Le service météo Open-Meteo a mis trop de temps à répondre (timeout). Réessayez dans un instant.",
            logging.WARNING,
        )

    if isinstance(exc, requests.ConnectionError):
        return (
            "Impossible de joindre le service météo Open-Meteo (problème réseau). Réessayez plus tard.",
            logging.WARNING,
        )

    if isinstance(exc, requests.HTTPError):
        status = exc.response.status_code if exc.response is not None else None
        if status == 429:
            return (
                "Limite de requêtes Open-Meteo atteinte (429). Patientez un moment avant de relancer l'analyse.",
                logging.WARNING,
            )
        if status is not None and status >= 500:
            return (
                f"Le service météo Open-Meteo rencontre une erreur temporaire ({status}). Réessayez plus tard.",
                logging.ERROR,
            )
        if status is not None and status >= 400:
            return (
                f"La requête envoyée au service météo a été refusée ({status}).",
                logging.WARNING,
            )
        return (
            "Erreur HTTP reçue depuis le service météo Open-Meteo.",
            logging.WARNING,
        )

    if isinstance(exc, requests.RequestException):
        return (
            "Erreur de communication avec l'API météo Open-Meteo.",
            logging.ERROR,
        )

    if isinstance(exc, (ValueError, KeyError, TypeError)):
        return (
            "Les données météo reçues sont invalides ou incomplètes.",
            logging.WARNING,
        )

    return (
        "Les données climatiques Open-Meteo sont momentanément indisponibles.",
        logging.ERROR,
    )


def _lignes_completes(lignes: list[dict]) -> list[dict]:
    """Filtre les lignes disposant des 4 indicateurs et du verdict (ignore d'éventuels NULL)."""
    champs = ('gdd_cumul_moyen', 'nb_jours_gel', 'nb_jours_stress_th', 'bilan_hydrique_mm', 'verdict')
    return [row for row in lignes if all(row.get(c) is not None for c in champs)]


def synthetiser_modeles(lignes_bdd: list[dict]) -> dict:
    """Agrège les 2 lignes relues depuis Fact_Indicateur : moyenne, marge ±|v1-v2|/2, fourchette [min ; max] et verdict."""
    m1, m2 = lignes_bdd[0], lignes_bdd[1]

    def stats(cle: str) -> dict:
        v1, v2 = float(m1[cle]), float(m2[cle])
        return {
            'moyenne': round((v1 + v2) / 2.0, 1),
            'marge': round(abs(v1 - v2) / 2.0, 1),
            'min': round(min(v1, v2), 1),
            'max': round(max(v1, v2), 1),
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
    """Prépare les séries multi-modèles triées chronologiquement par horizon pour Chart.js."""
    horizon_labels = {}

    for row in lignes_bdd:
        h_id = int(row.get('id_horizon', id_horizon_courant))
        if h_id not in horizon_labels:
            h_meta = horizons.get(h_id, {})
            horizon_labels[h_id] = (
                row.get('label_horizon')
                or h_meta.get('label')
                or h_meta.get('libelle_ihm')
                or f"Horizon {h_id}"
            )

    horizons_ordonnes = sorted(horizon_labels.keys())
    modeles = sorted({row['nom_modele'] for row in lignes_bdd if row.get('nom_modele')})
    palette = [
        {'border': '#2e86de', 'bg': 'rgba(46, 134, 222, 0.15)'},
        {'border': '#10ac84', 'bg': 'rgba(16, 172, 132, 0.15)'},
        {'border': '#ff9f43', 'bg': 'rgba(255, 159, 67, 0.15)'},
    ]

    index_map = {
        (row['nom_modele'], int(row.get('id_horizon', id_horizon_courant))): row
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

    besoin_eau = culture.get('besoin_eau_mm')
    seuil_bilan = round(-0.5 * float(besoin_eau if besoin_eau is not None else 450), 1)

    return {
        'labels': [horizon_labels[h_id] for h_id in horizons_ordonnes],
        'seuils': {
            'gdd': float(seuil_gdd),
            'gel': 5,
            'stress': 10,
            'bilan': seuil_bilan,
        },
        'series': {
            'gdd': serie_pour_indicateur('gdd_cumul_moyen'),
            'gel': serie_pour_indicateur('nb_jours_gel'),
            'stress': serie_pour_indicateur('nb_jours_stress_th'),
            'bilan': serie_pour_indicateur('bilan_hydrique_mm'),
        },
    }


def _construire_donnees_carte(
    communes: dict,
    culture: dict,
    horizons: dict,
    lignes_bdd: list[dict],
) -> dict:
    """Agrège les résultats par horizon et commune pour la carte Leaflet et le décalage 2050."""
    groupes: dict[tuple[str, int], list[dict]] = {}
    for row in _lignes_completes(lignes_bdd):
        cle = (str(row['code_insee']), int(row['id_horizon']))
        groupes.setdefault(cle, []).append(row)

    horizons_liste = sorted(horizons.values(), key=lambda h: h['annee_debut'])
    par_horizon: dict[str, dict] = {}
    verdicts_par_commune: dict[str, dict[int, str]] = {}

    for h in horizons_liste:
        h_id = h['id_horizon']
        points = []
        compteurs = {'VIABLE': 0, 'A_RISQUE': 0, 'NON_VIABLE': 0, 'NON_CALCULE': 0}
        lats_viables = []

        for code_insee, c in communes.items():
            lignes = groupes.get((code_insee, h_id), [])
            if len(lignes) >= 2:
                syn = synthetiser_modeles(lignes[:2])
                code_v = syn['verdict_code']
                compteurs[code_v] += 1
                if code_v == 'VIABLE':
                    lats_viables.append(c['latitude'])
                verdicts_par_commune.setdefault(code_insee, {})[h_id] = code_v

                points.append({
                    'code_insee': code_insee,
                    'nom': c['nom'],
                    'latitude': c['latitude'],
                    'longitude': c['longitude'],
                    'disponible': True,
                    'verdict_code': code_v,
                    'verdict_titre': syn['verdict_titre'],
                    'verdict_badge': syn['verdict_badge'],
                    'divergence': syn['divergence'],
                    'verdict_mri': syn['verdict_mri'],
                    'verdict_ec': syn['verdict_ec'],
                    'gdd': syn['gdd'],
                    'gel': syn['gel'],
                    'stress': syn['stress'],
                    'bilan': syn['bilan'],
                })
            else:
                compteurs['NON_CALCULE'] += 1
                verdicts_par_commune.setdefault(code_insee, {})[h_id] = 'NON_CALCULE'
                points.append({
                    'code_insee': code_insee,
                    'nom': c['nom'],
                    'latitude': c['latitude'],
                    'longitude': c['longitude'],
                    'disponible': False,
                    'verdict_code': 'NON_CALCULE',
                    'verdict_titre': 'Non encore analysée',
                    'verdict_badge': 'NON CALCULÉ',
                    'divergence': False,
                })

        lat_moy = round(sum(lats_viables) / len(lats_viables), 2) if lats_viables else None
        par_horizon[str(h_id)] = {
            'points': points,
            'compteurs': compteurs,
            'latitude_moyenne_viable': lat_moy,
        }

    if not horizons_liste:
        return {
            'culture': culture,
            'horizons': [],
            'par_horizon': {},
            'matrice': [],
            'bascules': [],
            'decalage_km_nord': None,
        }

    h_debut = horizons_liste[0]['id_horizon']
    h_fin = horizons_liste[-1]['id_horizon']
    matrice = []
    bascules = []

    for code_insee, c in sorted(communes.items(), key=lambda item: -item[1]['latitude']):
        etats = verdicts_par_commune.get(code_insee, {})
        v_debut = etats.get(h_debut, 'NON_CALCULE')
        v_fin = etats.get(h_fin, 'NON_CALCULE')
        changement = (
            v_debut != 'NON_CALCULE'
            and v_fin != 'NON_CALCULE'
            and v_debut != v_fin
        )
        if changement:
            bascules.append({
                'nom': c['nom'],
                'de': v_debut,
                'vers': v_fin,
            })
        matrice.append({
            'code_insee': code_insee,
            'nom': c['nom'],
            'latitude': c['latitude'],
            'verdicts': {str(h['id_horizon']): etats.get(h['id_horizon'], 'NON_CALCULE') for h in horizons_liste},
            'changement': changement,
        })

    lat_debut = par_horizon[str(h_debut)]['latitude_moyenne_viable']
    lat_fin = par_horizon[str(h_fin)]['latitude_moyenne_viable']
    decalage_km_nord = (
        round((lat_fin - lat_debut) * 111.0)
        if lat_debut is not None and lat_fin is not None
        else None
    )

    return {
        'culture': culture,
        'horizons': horizons_liste,
        'par_horizon': par_horizon,
        'matrice': matrice,
        'bascules': bascules,
        'decalage_km_nord': decalage_km_nord,
    }


@app.route('/', methods=['GET', 'POST'])
def home():
    consentement = request.cookies.get('rgpd_consent')
    if consentement == 'accepted':
        if 'id_session' not in session:
            session['id_session'] = str(uuid.uuid4())
        id_session_courant = session['id_session']
    else:
        id_session_courant = 'anonyme'

    communes, cultures, horizons = charger_referentiels()

    selection = {
        'code_insee': '21231' if '21231' in communes else next(iter(communes)),
        'id_culture': 1 if 1 in cultures else next(iter(cultures)),
        'id_horizon': 3 if 3 in horizons else next(iter(horizons)),
    }
    synthese = None
    contexte = None
    erreur = None
    avertissement = None
    chart_payload = None
    source_donnees = None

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

                payloads = []
                lignes_bdd = []
                try:
                    resultat_api = get_weather_series(
                        lat=commune['latitude'],
                        lon=commune['longitude'],
                        start_date=start_date,
                        end_date=end_date,
                        code_insee=code_insee,
                        nom_commune=commune['nom'],
                        id_culture=id_culture,
                        id_horizon=id_horizon,
                        horizon=horizon['label'],
                        id_session=id_session_courant,
                    )
                    if isinstance(resultat_api, dict):
                        payloads = resultat_api.get('data') or []
                        source_donnees = resultat_api.get('source')
                    else:
                        payloads = resultat_api
                        source_donnees = 'live'
                except ApiClientError as exc:
                    erreur, log_level = _formater_erreur_api(exc)
                    logger.log(
                        log_level,
                        "ApiClientError (%s, status=%s, retryable=%s, commune=%s) : %s",
                        exc.code,
                        exc.status_code,
                        exc.retryable,
                        code_insee,
                        exc,
                    )
                except ValueError as exc:
                    logger.warning("Coordonnées ou paramètres API invalides (%s) : %s", code_insee, exc)
                    erreur = "Coordonnées GPS invalides pour la commune sélectionnée."
                except (
                    requests.Timeout,
                    requests.ConnectionError,
                    requests.HTTPError,
                    requests.RequestException,
                    KeyError,
                    TypeError,
                ) as exc:
                    erreur, log_level = _formater_erreur_api(exc)
                    logger.log(log_level, "Erreur API Open-Meteo (%s) : %s", code_insee, exc)

                if not erreur and (not isinstance(payloads, list) or len(payloads) < 2):
                    logger.warning(
                        "Réponse API incomplète pour %s (nb_series=%s)",
                        code_insee,
                        len(payloads) if isinstance(payloads, list) else 0,
                    )
                    erreur = "Les données climatiques Open-Meteo sont indisponibles ou incomplètes. Réessayez dans quelques instants."

                # Calcul + enregistrement si l'API / le cache a répondu
                if not erreur:
                    try:
                        resultats = [
                            calculer_objet(obj, id_fait=idx)
                            for idx, obj in enumerate(payloads, start=1)
                        ]
                        enregistrer_faits(resultats, id_session_courant)
                        lignes_bdd = _lignes_completes(lire_faits(code_insee, id_culture, id_horizon))
                        if len(lignes_bdd) < 2:
                            erreur = "Impossible de relire les résultats enregistrés en base de données."
                    except (ValueError, KeyError) as exc:
                        logger.warning("Payload météo inexploitable pour calcul : %s", exc)
                        erreur = "Les données reçues sont invalides pour calculer les indicateurs agronomiques."
                    except mysql.connector.Error as e:
                        logger.error("Erreur MySQL : %s", e)
                        erreur = "Erreur lors de l'enregistrement ou de la lecture en base de données."
                else:
                    # Repli sur les résultats déjà persistés en BDD si Open-Meteo est en panne
                    try:
                        secours_bdd = _lignes_completes(lire_faits(code_insee, id_culture, id_horizon))
                        if len(secours_bdd) >= 2:
                            lignes_bdd = secours_bdd
                            source_donnees = 'bdd_secours'
                            avertissement = (
                                "Le service Open-Meteo est momentanément indisponible : "
                                "affichage des derniers résultats enregistrés en base de données."
                            )
                            erreur = None
                            logger.warning("Repli BDD réussi pour (%s, %s, %s)", code_insee, id_culture, id_horizon)
                    except mysql.connector.Error as e:
                        logger.error("Erreur MySQL lors du repli BDD : %s", e)

                if not erreur and len(lignes_bdd) >= 2:
                    synthese = synthetiser_modeles(lignes_bdd)
                    contexte = {
                        'commune': commune,
                        'culture': culture,
                        'horizon': horizon,
                    }
                    try:
                        lignes_courbe = lignes_bdd
                        if lire_faits_evolution is not None:
                            evo = _lignes_completes(lire_faits_evolution(code_insee, id_culture))
                            if evo:
                                lignes_courbe = evo

                        chart_payload = construire_payload_chartjs(
                            lignes_bdd=lignes_courbe,
                            culture=culture,
                            horizons=horizons,
                            id_horizon_courant=id_horizon,
                        )
                    except Exception as e:
                        logger.warning("Impossible de préparer le payload Chart.js : %s", e)

    return render_template(
        'index.html',
        communes=communes,
        cultures=cultures,
        horizons=horizons,
        selection=selection,
        synthese=synthese,
        contexte=contexte,
        erreur=erreur,
        avertissement=avertissement,
        chart_payload=chart_payload,
        source_donnees=source_donnees,
    )


@app.route('/api/carte')
def api_carte():
    communes, cultures, horizons = charger_referentiels()
    raw_culture = (request.args.get('id_culture') or '').strip()

    try:
        id_culture = int(raw_culture) if raw_culture else next(iter(cultures))
    except ValueError:
        return jsonify({'erreur': 'Identifiant de culture invalide.'}), 400

    if id_culture not in cultures:
        return jsonify({'erreur': 'Culture inconnue.'}), 404

    lignes = []
    if lire_faits_carte is not None:
        try:
            lignes = lire_faits_carte(id_culture)
        except mysql.connector.Error as e:
            logger.error("Erreur MySQL dans /api/carte : %s", e)
            return jsonify({'erreur': 'Erreur lors de la lecture en base de données.'}), 500

    payload = _construire_donnees_carte(communes, cultures[id_culture], horizons, lignes)
    return jsonify(payload)


@app.route('/mentions-legales')
def mentions_legales():
    return render_template('mentions_legales.html')


@app.route('/consentement', methods=['POST'])
def gerer_consentement():
    choix = request.form.get('choix')
    cible = request.form.get('cible')
    if cible not in ('home', 'mentions_legales'):
        cible = 'home'

    reponse = make_response(redirect(url_for(cible)))

    if choix == 'accepter':
        if 'id_session' not in session:
            session['id_session'] = str(uuid.uuid4())
        reponse.set_cookie(
            'rgpd_consent',
            'accepted',
            max_age=180 * 24 * 3600,
            httponly=True,
            samesite='Lax',
            secure=request.is_secure,
        )
    elif choix == 'refuser':
        ancien_id = session.pop('id_session', None)
        if ancien_id and anonymiser_session is not None:
            try:
                anonymiser_session(ancien_id)
            except mysql.connector.Error as e:
                logger.error("Erreur lors de l'anonymisation au refus RGPD : %s", e)
        reponse.set_cookie(
            'rgpd_consent',
            'refused',
            max_age=180 * 24 * 3600,
            httponly=True,
            samesite='Lax',
            secure=request.is_secure,
        )

    return reponse


@app.route('/effacer-session', methods=['POST'])
def effacer_session():
    id_session = session.get('id_session')
    if id_session and anonymiser_session is not None:
        try:
            anonymiser_session(id_session)
        except mysql.connector.Error as e:
            logger.error("Erreur lors de l'anonymisation de la session en BDD : %s", e)
    session.clear()
    flash("Votre session et vos préférences RGPD ont bien été supprimées.")
    reponse = make_response(redirect(url_for('mentions_legales')))
    reponse.delete_cookie('rgpd_consent')
    return reponse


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