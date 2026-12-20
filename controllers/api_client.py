import hashlib
import json
import logging
import os
from pathlib import Path
import time
import uuid
import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

MODELES = ["MRI_AGCM3_2_S", "EC_Earth3P_HR"]
TTL_CACHE_SECONDES = 86400  # 24h = temps de la duree de vie d'un fichier cache

RACINE_PROJET = Path(__file__).resolve().parent.parent
DOSSIER_CACHE_DEFAUT = RACINE_PROJET / "data" / "cache"


class ApiClientError(Exception):
    """Erreur métier explicite remontée vers Flask sans casser le contrat."""

    def __init__(
        self,
        code: str,
        user_message: str,
        status_code: int | None = None,
        retryable: bool = False,
    ):
        super().__init__(user_message)
        self.code = code
        self.user_message = user_message
        self.status_code = status_code
        self.retryable = retryable


def construire_cle_cache(
    code_insee: str,
    id_culture: int,
    id_horizon: int,
) -> str:
    """Calcule le hash SHA-256 pour la demande complète (partagé entre sessions)."""
    payload = {
        "code_insee": str(code_insee),
        "id_culture": int(id_culture),
        "id_horizon": int(id_horizon),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def lire_cache(
    code_insee: str,
    id_culture: int,
    id_horizon: int,
    dossier_cache: str | Path = DOSSIER_CACHE_DEFAUT,
    ttl_secondes: int | None = TTL_CACHE_SECONDES,
) -> list[dict] | None:
    """Lit la liste complète des modèles en cache si présente et non expirée (24h)."""
    cle = construire_cle_cache(code_insee, id_culture, id_horizon)
    fichier = Path(dossier_cache) / f"{cle}.json"
    if not fichier.exists():
        return None
    try:
        if ttl_secondes is not None:
            age = time.time() - fichier.stat().st_mtime
            if age > ttl_secondes:
                return None
        data = json.loads(fichier.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(data, list) or len(data) == 0:
        return None
    return data


def lire_cache_secours(
    code_insee: str,
    id_culture: int,
    id_horizon: int,
    dossier_cache: str | Path = DOSSIER_CACHE_DEFAUT,
) -> list[dict] | None:
    """Relit un fichier cache existant même expiré en cas d'indisponibilité API."""
    cle = construire_cle_cache(code_insee, id_culture, id_horizon)
    fichier = Path(dossier_cache) / f"{cle}.json"
    if not fichier.exists():
        return None
    try:
        data = json.loads(fichier.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(data, list) or len(data) == 0:
        return None
    return data


def ecrire_cache(
    series_formatees: list[dict],
    dossier_cache: str | Path = DOSSIER_CACHE_DEFAUT,
) -> Path:
    """
    Écrit la liste complète (les 2 modèles collés ensemble) dans data/cache/<hash>.json,
    exactement au même format que series-exemple.json.
    """
    if not series_formatees:
        raise ValueError("Impossible de mettre en cache une série vide.")

    meta = series_formatees[0]["metadonnees"]
    cle = construire_cle_cache(
        code_insee=meta["code_insee"],
        id_culture=meta["id_culture"],
        id_horizon=meta["id_horizon"],
    )

    dossier = Path(dossier_cache)
    dossier.mkdir(parents=True, exist_ok=True)
    fichier = dossier / f"{cle}.json"

    fichier.write_text(
        json.dumps(series_formatees, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return fichier


def _erreur_depuis_statut_http(status: int | None) -> ApiClientError:
    if status == 429:
        return ApiClientError(
            code="rate_limit",
            user_message="Limite de requêtes Open-Meteo atteinte (429). Réessayez dans un instant.",
            status_code=status,
            retryable=True,
        )
    if status is not None and status >= 500:
        return ApiClientError(
            code="server_error",
            user_message=f"Le service météo Open-Meteo est temporairement indisponible ({status}).",
            status_code=status,
            retryable=True,
        )
    if status is not None and status >= 400:
        return ApiClientError(
            code="client_error",
            user_message=f"La requête envoyée au service météo a été refusée ({status}).",
            status_code=status,
            retryable=False,
        )
    return ApiClientError(
        code="http_error",
        user_message="Erreur HTTP reçue depuis le service météo Open-Meteo.",
        status_code=status,
        retryable=True,
    )


def fetch_weather_data(lat: float, lon: float, start_date: str, end_date: str) -> dict:
    """Récupère les données climatiques pour les deux modèles du contrat en un seul appel."""
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError(f"Coordonnées GPS invalides : lat={lat}, lon={lon}")

    api_key = (os.environ.get("OPENMETEO_API_KEY") or "").strip()

    if api_key:
        url = "https://customer-climate-api.open-meteo.com/v1/climate"
    else:
        url = "https://climate-api.open-meteo.com/v1/climate"

    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "models": ",".join(MODELES),
        "daily": [
            "temperature_2m_max",
            "temperature_2m_min",
            "temperature_2m_mean",
            "precipitation_sum",
            "et0_fao_evapotranspiration_sum",
        ],
        "timezone": "Europe/Paris",
    }

    if api_key:
        params["apikey"] = api_key

    max_tentatives = 2
    payload = None

    for tentative in range(1, max_tentatives + 1):
        try:
            response = requests.get(url, params=params, timeout=(5, 25))
            response.raise_for_status()
            payload = response.json()
            break
        except requests.Timeout as exc:
            logger.warning("Timeout Open-Meteo (tentative %d/%d) : %s", tentative, max_tentatives, exc)
            if tentative < max_tentatives:
                time.sleep(1.5)
                continue
            raise ApiClientError(
                code="timeout",
                user_message="Le service météo Open-Meteo a mis trop de temps à répondre (timeout).",
                retryable=True,
            ) from exc
        except requests.ConnectionError as exc:
            est_timeout = "timed out" in str(exc).lower()
            logger.warning("Erreur réseau Open-Meteo (tentative %d/%d) : %s", tentative, max_tentatives, exc)
            if tentative < max_tentatives:
                time.sleep(1.5)
                continue
            if est_timeout:
                raise ApiClientError(
                    code="timeout",
                    user_message="Le service météo Open-Meteo a mis trop de temps à répondre (timeout).",
                    retryable=True,
                ) from exc
            raise ApiClientError(
                code="network_error",
                user_message="Impossible de joindre le service météo Open-Meteo (problème réseau).",
                retryable=True,
            ) from exc
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            err = _erreur_depuis_statut_http(status)
            logger.warning("HTTPError Open-Meteo (%s, tentative %d/%d) : %s", status, tentative, max_tentatives, exc)
            if status is not None and status >= 500 and tentative < max_tentatives:
                time.sleep(1.5)
                continue
            raise err from exc
        except requests.RequestException as exc:
            logger.error("Erreur requête Open-Meteo : %s", exc)
            raise ApiClientError(
                code="request_error",
                user_message="Erreur de communication avec l'API météo Open-Meteo.",
                retryable=True,
            ) from exc
        except ValueError as exc:
            logger.warning("JSON Open-Meteo invalide : %s", exc)
            raise ApiClientError(
                code="invalid_json",
                user_message="La réponse météo reçue est illisible ou mal structurée.",
                retryable=False,
            ) from exc

    if not isinstance(payload, dict) or not payload:
        raise ApiClientError(
            code="empty_payload",
            user_message="Réponse vide reçue depuis le service météo Open-Meteo.",
            retryable=True,
        )
    if payload.get("error"):
        raison = payload.get("reason") or "Erreur renvoyée par l'API météo."
        logger.warning("Erreur logique Open-Meteo : %s", raison)
        raise ApiClientError(
            code="api_error",
            user_message="Le service météo Open-Meteo a rejeté la demande de données.",
            retryable=False,
        )

    return payload



def format_to_dev_contract(
    raw_data: dict,
    code_insee: str,
    nom_commune: str,
    id_culture: int,
    id_horizon: int,
    horizon: str,
    id_session: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
) -> list[dict]:
    """Découpe la réponse Open-Meteo en un objet par modèle selon le contrat."""
    daily = raw_data.get("daily", {})
    dates = daily.get("time", [])
    if not dates:
        return []

    session_id = id_session or str(uuid.uuid4())
    lat_val = raw_data.get("latitude") if raw_data.get("latitude") is not None else latitude
    lon_val = raw_data.get("longitude") if raw_data.get("longitude") is not None else longitude

    resultats = []
    for nom_modele in MODELES:
        tmins = daily.get(f"temperature_2m_min_{nom_modele}", daily.get("temperature_2m_min", []))
        tmaxs = daily.get(f"temperature_2m_max_{nom_modele}", daily.get("temperature_2m_max", []))
        tmoys = daily.get(f"temperature_2m_mean_{nom_modele}", daily.get("temperature_2m_mean", []))
        precips = daily.get(f"precipitation_sum_{nom_modele}", daily.get("precipitation_sum", []))
        et0s = daily.get(
            f"et0_fao_evapotranspiration_sum_{nom_modele}",
            daily.get("et0_fao_evapotranspiration_sum", []),
        )

        series_meteo = [
            {
                "date": date,
                "t_min": tmin,
                "t_max": tmax,
                "t_moy": tmoy,
                "precip": precip,
                "et0": et0,
            }
            for date, tmin, tmax, tmoy, precip, et0 in zip(dates, tmins, tmaxs, tmoys, precips, et0s)
            if None not in (date, tmin, tmax, tmoy, precip, et0)
        ]

        if not series_meteo:
            continue

        resultats.append(
            {
                "metadonnees": {
                    "code_insee": code_insee,
                    "nom_commune": nom_commune,
                    "latitude": lat_val,
                    "longitude": lon_val,
                    "id_culture": id_culture,
                    "id_horizon": id_horizon,
                    "horizon": horizon,
                    "nom_modele": nom_modele,
                    "id_session": session_id,
                },
                "series_meteo": series_meteo,
            }
        )

    return resultats


def get_weather_series(
    lat: float,
    lon: float,
    start_date: str,
    end_date: str,
    code_insee: str,
    nom_commune: str,
    id_culture: int,
    id_horizon: int,
    horizon: str,
    id_session: str | None = None,
    dossier_cache: str | Path = DOSSIER_CACHE_DEFAUT,
    ttl_secondes: int | None = TTL_CACHE_SECONDES,
) -> list[dict]:
    """
    1. Cherche dans data/cache/<hash>.json (liste complète des modèles).
    2. Si présent et non expiré (< 24h), renvoie directement les données sans appeler l'API.
    3. Si absent ou expiré (> 24h, conservé pour le repli de secours), appelle l'API,
       formate, met à jour le fichier cache et renvoie les séries.
       En cas d'erreur API transitoire (429, 5xx, timeout, réseau), tente un repli
       sur le cache de secours si présent.
    """
    en_cache = lire_cache(
        code_insee=code_insee,
        id_culture=id_culture,
        id_horizon=id_horizon,
        dossier_cache=dossier_cache,
        ttl_secondes=ttl_secondes,
    )
    if en_cache is not None:
        return en_cache

    try:
        raw_data = fetch_weather_data(lat, lon, start_date, end_date)
        session_id = id_session or str(uuid.uuid4())
        formatees = format_to_dev_contract(
            raw_data=raw_data,
            code_insee=code_insee,
            nom_commune=nom_commune,
            id_culture=id_culture,
            id_horizon=id_horizon,
            horizon=horizon,
            id_session=session_id,
            latitude=lat,
            longitude=lon,
        )
        if len(formatees) < len(MODELES):
            raise ApiClientError(
                code="incomplete_payload",
                user_message="Les données climatiques Open-Meteo sont incomplètes ou vides.",
                retryable=True,
            )

        try:
            ecrire_cache(formatees, dossier_cache=dossier_cache)
        except OSError as exc:
            logger.warning("Impossible d'écrire le cache disque (%s) : %s", code_insee, exc)

        return formatees
    except ApiClientError as exc:
        if exc.retryable:
            secours = lire_cache_secours(
                code_insee=code_insee,
                id_culture=id_culture,
                id_horizon=id_horizon,
                dossier_cache=dossier_cache,
            )
            if secours is not None:
                logger.warning("Repli cache de secours après %s (%s)", exc.code, code_insee)
                return secours
        raise
