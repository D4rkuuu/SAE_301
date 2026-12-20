# Climat & Cultures — Projections agro-climatiques (SAÉ 3.01)

**Application déployée en production :** [https://sae301ambprz.alwaysdata.net](https://sae301ambprz.alwaysdata.net)  
**Dépôt GitHub :** [https://github.com/D4rkuuu/SAE_301](https://github.com/D4rkuuu/SAE_301)

---

## Présentation du projet

**Climat & Cultures** est une application web d'aide à la décision agronomique développée dans le cadre de la SAÉ 3.01 (BUT Informatique, UPEC — IUT Créteil-Vitry, Équipe 8). Elle évalue la viabilité de cultures agricoles françaises à l'horizon 2050 à partir des projections climatiques journalières **CMIP6 (HighResMIP)** fournies par l'API **Open-Meteo**.

### Périmètre fonctionnel (Jalon 4 — Version finale)

- **Référentiels dynamiques chargés depuis MySQL :**
  - **11 communes françaises :** Avignon, Bordeaux, Briançon, Clermont-Ferrand, Dijon, Lille, Lyon, Montpellier, Rennes, Strasbourg, Toulouse.
  - **5 cultures :** Blé tendre (hiver), Colza (hiver), Maïs grain, Pomme de terre, Vigne (raisin de cuve).
  - **3 horizons temporels :** `2020-2029`, `2030-2039`, `2040-2049`.
- **4 indicateurs agro-climatiques & verdict multi-modèles :**
  - **Maturité (GDD)** : cumul annuel de degrés-jours de croissance comparé au seuil de maturité de la culture.
  - **Risque de gel** : nombre moyen de jours de gel tardif (avril–mai) sous le seuil critique de la culture.
  - **Stress thermique** : nombre moyen de jours chauds (juin–août) au-dessus du seuil de stress de la culture.
  - **Bilan hydrique (P − ET0)** : précipitations moins évapotranspiration de référence calculée par la formule de **Hargreaves FAO-56** (avec contrôle qualité par rapport à l'ET0 Open-Meteo).
  - **Verdict global coloré** (`VIABLE`, `A_RISQUE`, `NON_VIABLE`) synthétisé à partir des deux modèles climatiques (`MRI_AGCM3_2_S` et `EC_Earth3P_HR`).
- **Visualisation de l'incertitude :**
  - Affichage sur chaque KPI de la moyenne, de la **fourchette explicite `[min ; max]`** entre les deux modèles et de la marge `±`.
  - Signalement automatique sur le bandeau de verdict et sur la carte lorsque les deux modèles divergent sur la viabilité.
- **Courbes d'évolution & carte interactive du décalage 2050 :**
  - **4 graphiques Chart.js** comparant les deux modèles sur les 3 horizons avec tracé des seuils agronomiques critiques (`GDD`, `5 j` gel, `10 j` stress thermique, `-0,5 × besoin_eau_mm`).
  - **Carte interactive Leaflet** (`/api/carte`) des 11 communes avec changement d'horizon, bouton **▶ Animer** (`2020-2029` → `2040-2049`), popups détaillées (fourchettes + divergences) et **matrice Nord → Sud** calculant le décalage moyen en kilomètres et les changements de statut.
- **Robustesse & résilience (« démo sans filet ») :**
  - Validation stricte des champs `POST /` contre les référentiels MySQL.
  - Gestion fine des erreurs Open-Meteo (`ApiClientError` : timeout, réseau, HTTP 429/5xx/4xx, JSON invalide), timeout `(5, 25)` avec nouvelle tentative automatique.
  - Stratégie de repli à 3 niveaux : cache disque 24 h → cache disque de secours (même expiré) → repli sur les résultats déjà persistés dans `Fact_Indicateur` (avec bandeau d'information utilisateur).
  - Pages d'erreur personnalisées (`404` et `500`).
- **RGPD & accessibilité :**
  - **Fonctionnement sans compte par conception (minimisation RGPD) :** aucune donnée nominative collectée, aucun traceur publicitaire.
  - **Consentement explicite (`/consentement`) :** bandeau permettant d'accepter un identifiant de session anonyme (UUID) ou de refuser sans blocage du service (navigation et enregistrement sous `'anonyme'`).
  - **Droit à l'effacement (`/effacer-session`) :** anonymisation de l'`id_session` dans `Fact_Indicateur`, suppression de la session Flask et réinitialisation du cookie `rgpd_consent` (avec toast de confirmation sur `/mentions-legales`).
  - Navigation clavier (`:focus-visible`, contrôles radio accessibles), attributs `aria-label` / `role` et mise en page responsive.

---

## Architecture technique

L'application suit un **schéma en étoile** alimenté à la demande (les séries météorologiques journalières brutes ne sont pas stockées en base de données) :

1. **Formulaire (`POST /`)** : validation stricte de `(code_insee, id_culture, id_horizon)` contre les tables de dimensions.
2. **Acquisition & cache (`controllers/api_client.py`)** : interrogation d'Open-Meteo CMIP6 avec retry automatique et mise en cache locale sur disque (`data/cache/<sha256>.json`, TTL 24 h, conservé comme cache de secours en cas de panne API).
3. **Calcul agronomique (`models/indicateurs.py`)** : calcul des 4 indicateurs (dont ET0 Hargreaves) et du verdict par modèle climatique.
4. **Persistance & restitution (`models/db.py`, `app.py`)** : enregistrement idempotent dans `Fact_Indicateur` (`INSERT ... ON DUPLICATE KEY UPDATE`), relecture de la synthèse courante (`lire_faits`), de l'évolution multi-horizons (`lire_faits_evolution`) et des projections géographiques (`lire_faits_carte` via `/api/carte`).

### Routes Flask

| Route | Méthode(s) | Rôle |
| :--- | :--- | :--- |
| `/` | `GET`, `POST` | Tableau de bord principal : formulaire, verdict, 4 KPI avec fourchettes, 4 courbes Chart.js et carte Leaflet 2050 |
| `/api/carte` | `GET` | API JSON retournant les verdicts par horizon, les fourchettes et la matrice Nord → Sud pour la carte Leaflet |
| `/mentions-legales` | `GET` | Mentions légales, sources CMIP6/agronomiques et gestion du consentement RGPD |
| `/consentement` | `POST` | Enregistre le choix RGPD (`accepted` / `refused`) dans le cookie `rgpd_consent` et anonymise en cas de refus |
| `/effacer-session` | `POST` | Anonymise la session en BDD, vide la session Flask et réinitialise le consentement RGPD |

---

## Installation et lancement en local

### Prérequis

- Python 3.10+ et un accès à la base MySQL (schéma en étoile peuplé).

### Étapes

1. Créer et activer un environnement virtuel à la racine du projet :
   ```bash
   python -m venv venv
   # Windows : venv\Scripts\activate
   # Linux / macOS : source venv/bin/activate
   pip install -r requirements.txt
   ```
2. Créer un fichier `.env` à la racine (non versionné) avec vos paramètres :
   ```env
   DB_HOST=mysql-sae301ambprz.alwaysdata.net
   DB_USER=votre_utilisateur
   DB_PASSWORD=votre_mot_de_passe
   DB_NAME=sae301ambprz_climat
   SECRET_KEY=une_cle_secrete_aleatoire
   OPENMETEO_API_KEY=votre_cle_optionnelle
   ```
3. Lancer le serveur Flask :
   ```bash
   python app.py
   ```
   L'application est accessible sur `http://127.0.0.1:5000`.

---

## Structure du projet (Jalon 4)

```text
SAE_301/
├── controllers/
│   └── api_client.py                  # Client API Open-Meteo, retry, ApiClientError, cache 24 h et cache de secours
├── data/
│   ├── commune.csv                    # Référentiel des communes
│   ├── referentiel_cultures_final.csv # Seuils agronomiques des 5 cultures
│   └── series_test.csv                # Jeux de données de test
├── doc/
│   ├── contrat_interface.md           # Contrat d'interface API / calculs / BDD
│   ├── livrable.md                    # Suivi des livrables
│   └── schema_etoile.png              # Schéma en étoile de la base MySQL
├── models/
│   ├── db.py                          # Connexion MySQL, référentiels, faits, évolution, carte et anonymisation RGPD
│   ├── indicateurs.py                 # Calcul des 4 indicateurs agronomiques et verdicts
│   └── test_api.py                    # Tests du client API
├── static/
│   └── style.css                      # Styles du tableau de bord, courbes, carte Leaflet, bandeau RGPD et focus clavier
├── templates/
│   ├── index.html                     # Interface principale (verdict, KPI, Chart.js, carte Leaflet 2050, bandeau RGPD)
│   ├── mentions_legales.html          # Mentions légales, gestion du consentement et effacement de session
│   └── erreur.html                    # Pages d'erreur personnalisées (404 / 500)
├── app.py                             # Application Flask, routes (/, /api/carte, RGPD) et repli BDD
├── generate_samples.py                # Génération de jeux d'essai
├── test_calculs_data.py               # Tests unitaires des calculs agronomiques
├── requirements.txt                   # Dépendances Python
├── README.md                          # Documentation du projet et installation
├── CHARTE-IA.md                       # Charte d'utilisation de l'IA
├── TRAME-RAPPORT.md                   # Trame du rapport
├── TRAME-REVUE-SPRINT.md              # Fiche de revue du Sprint 1 (J3)
└── TRAME-REVUE-SPRINT2.md             # Fiche de revue du Sprint 2 (J4)
```