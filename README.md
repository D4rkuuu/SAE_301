# Climat & Cultures — Projections agro-climatiques (SAÉ 3.01)

**Application déployée en production :** [https://sae301ambprz.alwaysdata.net](https://sae301ambprz.alwaysdata.net)

---

## Présentation du projet

**Climat & Cultures** est une application web d'aide à la décision agronomique développée dans le cadre de la SAÉ 3.01 (BUT Informatique). Elle permet d'évaluer l'impact du changement climatique sur différentes cultures agricoles en France à l'horizon 2050, à partir de projections climatiques journalières issues du programme **CMIP6 (HighResMIP)** via l'API **Open-Meteo**.

### Périmètre fonctionnel (Jalon 3 — MVP)
- **Paramètres d'analyse dynamiques** chargés depuis la base de données MySQL :
  - **4 communes** : Dijon, Strasbourg, Lille, Rennes.
  - **5 cultures** : Blé tendre (hiver), Colza (hiver), Maïs grain, Pomme de terre, Vigne (raisin de cuve).
  - **3 horizons temporels** : 2020–2029, 2030–2039, 2040–2049.
- **Comparaison multi-modèles** : interrogation conjointe des modèles climatiques `MRI_AGCM3_2_S` et `EC_Earth3P_HR` avec calcul de la moyenne et de l'écart d'incertitude (`±`).
- **Indicateur affiché (J3)** : **Maturité (GDD — Degrés-jours de croissance)** comparée au seuil de maturité de la culture sélectionnée. *(Les indicateurs complémentaires — risque de gel, stress thermique, bilan hydrique — le verdict global et le profil mensuel graphique sont prévus pour le Jalon 4.)*

---

## Architecture technique

L'application repose sur un **schéma en étoile** alimenté à la demande (les séries météorologiques brutes ne sont pas stockées en base de données) :

1. **Sélection utilisateur (`POST /`)** : choix de la commune, de la culture et de l'horizon.
2. **Acquisition des données (`DEV/controllers/api_client.py`)** : récupération des séries climatiques via l'API Open-Meteo avec mise en cache locale sur disque (`data/cache/`, créé automatiquement à l'exécution, clé SHA-256 partagée entre sessions, TTL 24 h).
3. **Calcul des indicateurs (`DEV/models/indicateurs.py`)** : traitement agronomique des séries par modèle climatique.
4. **Persistance et restitution (`DEV/models/db.py`)** : insertion ou mise à jour des résultats dans la table de faits `Fact_Indicateur` (`INSERT ... ON DUPLICATE KEY UPDATE`), puis relecture avec jointures sur les tables de dimensions (`Dim_Commune`, `Dim_Culture`, `Dim_Horizon`, `Dim_Modele`) pour l'affichage dans `DEV/templates/index.html`.

---

## Structure de l'archive (`J3-Sprint1-Le_MVP`)

```text
J3-Sprint1-Le_MVP/
├── Commun/
│   ├── img/                        # Captures d'écran datées (site en prod, phpMyAdmin, cache, restitutions)
│   ├── PLAN_DE_CONTINUITE.md       # Plan de continuité (reprise de poste et procédures d'incident)
│   ├── README.md                   # Présentation du projet, URL déployée et guide d'installation
│   ├── Tests_realises.pdf          # Preuves datées des tests DEV et DATA
│   └── TRAME-REVUE-SPRINT.md       # Fiche de revue du Sprint 1 (objectifs, réalisé, obstacles, plan J4)
├── DATA/
│   ├── indicateurs.py              # Module complet de calcul, générateur synthétique et 15 tests unitaires
│   ├── peuplement_dimensions.sql   # Script SQL de peuplement des 4 tables de dimensions
│   ├── requete_etoiles.sql         # Requête SQL en étoile validée sur la BDD AlwaysData
│   └── test-indicateurs-gdd.py     # Script autonome GDD : calcul, insertion BDD et restitution graphique
└── DEV/
    ├── controllers/
    │   └── api_client.py           # Client API Open-Meteo, gestion du cache disque et clé API
    ├── models/
    │   ├── db.py                   # Connexion MySQL, chargement des dimensions et lecture/écriture des faits
    │   └── indicateurs.py          # Module de calcul des indicateurs agronomiques intégré à Flask
    ├── static/
    │   └── style.css               # Feuille de style de l'application
    ├── templates/
    │   ├── index.html              # Interface principale et tableau de bord
    │   ├── mentions_legales.html   # Page d'informations légales et confidentialité (RGPD)
    │   └── erreur.html             # Pages d'erreur personnalisées (404 / 500)
    ├── app.py                      # Point d'entrée Flask, routes (/, /mentions-legales) et gestion d'erreurs
    └── requirements.txt            # Dépendances Python
```