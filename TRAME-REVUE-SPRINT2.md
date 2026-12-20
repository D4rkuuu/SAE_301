# 🔁 Revue de sprint — Équipe `8` — Sprint n° `2`

- **Période :** `[du 02/12/2026 au 20/12/2026]`
- **Présents :** `[Adrien Roj | Lloyd Poncet | Emmanuel Appiah | David Zhou | Akram Ben Abdallah]`

## 1. Objectifs prévus pour ce sprint

- **Activer les 4 indicateurs et la visualisation de l'incertitude (DEV + DATA) :** afficher la maturité GDD, le risque de gel, le stress thermique et le bilan hydrique ($P - ET_0$ Hargreaves), ainsi que le verdict multi-modèles (`MRI_AGCM3_2_S` et `EC_Earth3P_HR`) avec fourchettes `[min ; max]`, écart `±` et signalement des divergences.
- **Restituer l'évolution et le décalage climatique 2050 (DEV + DATA) :** enrichir le référentiel à 11 communes françaises, tracer les courbes d'évolution multi-horizons (`2020-2029` → `2030-2039` → `2040-2049`) et intégrer une carte interactive du décalage des zones de culture.
- **Fiabiliser l'application et finaliser la conformité RGPD (DEV) :** durcir la gestion des erreurs Open-Meteo (timeouts, erreurs HTTP, retry, repli cache et BDD), valider strictement les entrées, améliorer l'accessibilité clavier/WCAG et implémenter le triptyque RGPD complet (consentement, anonymisation, effacement).
- **Clôturer la livraison finale J4 (Équipe) :** mettre à jour le `README.md`, le Journal IA et le plan de continuité, déployer et recetter en production sur AlwaysData (`https://sae301ambprz.alwaysdata.net`), poser le tag `jalon-4` et préparer une archive `.zip` propre.

## 2. Réalisé

**💻 Pôle DEV**
- **Indicateurs, verdict & incertitude :** réactivation des 4 KPI agro-climatiques et du bandeau de verdict coloré (`VIABLE`, `A_RISQUE`, `NON_VIABLE`) avec affichage explicite des fourchettes inter-modèles (`[min ; max]` et `±`) et alerte dédiée en cas de désaccord entre `MRI_AGCM3_2_S` et `EC_Earth3P_HR`.
- **Courbes d'évolution multi-horizons (Chart.js) :** refonte des 4 graphiques pour afficher l'évolution sur les 3 horizons (`lire_faits_evolution()`), intégration des vrais seuils agronomiques critiques (`GDD`, `5 j` gel, `10 j` stress, `-0,5 × besoin_eau_mm`), repères hors échelle (`↑`/`↓`) et correction des chevauchements d'étiquettes avec la légende.
- **Carte interactive & décalage 2050 (Leaflet) :** création de la route JSON `/api/carte` et de la fonction `lire_faits_carte()` ; carte interactive des 11 communes avec changement d'horizon, mode animation (`▶ Animer`), popups détaillées (fourchettes + divergences matérialisées en bordure pointillée), matrice comparative Nord → Sud et calcul du décalage moyen en km.
- **Robustesse API & « démo sans filet » :** gestion fine des exceptions via `ApiClientError` (`timeout`, `network_error`, `rate_limit` 429, `server_error` 5xx, `invalid_json`), timeout ajusté `(5, 25)` avec nouvelle tentative automatique, conservation du cache disque expiré comme cache de secours (`lire_cache_secours`), repli ultime sur `Fact_Indicateur` (`bdd_secours` avec bandeau d'avertissement bleu), validation stricte du formulaire `POST /` contre MySQL et protection contre les `NULL`.
- **RGPD complet & accessibilité :** bandeau de consentement (`/consentement`, choix Accepter / Refuser au même niveau sans blocage du service, cookie `rgpd_consent` `HttpOnly` / `SameSite=Lax`), mode `'anonyme'` par défaut ou au refus, anonymisation des lignes en BDD (`anonymiser_session()`) et bouton d'effacement/réinitialisation avec notification toast sur `/mentions-legales` ; navigation clavier restaurée (`:focus-visible`, boutons radio accessibles), attributs `aria-label` / `role` et pages d'erreur `404` / `500` personnalisées.
- **Sécurité / périmètre retenu :** absence volontaire de compte utilisateur par principe de minimisation RGPD (aucune donnée nominative stockée, zéro secret en dur dans le dépôt).

**📊 Pôle DATA**
- **Fait :** consolidation des 4 indicateurs et des règles de verdict (`VIABLE`, `A_RISQUE`, `NON_VIABLE`) sur les deux modèles climatiques et les 3 horizons ; enrichissement du référentiel à 11 communes françaises représentatives (Nord, Sud, Est, Ouest et altitude) ; contrôle qualité des données et alignement des livrables DATA.
- **En cours / non fait :** vérification finale de la présence de l'ensemble des livrables DATA dans l'archive d'équipe avant dépôt.

**👥 Intégration commune**
- Intégration de bout en bout entre la BDD AlwaysData (schéma en étoile enrichi à 11 communes), le module de calcul `models/indicateurs.py` et l'application Flask déployée sur `https://sae301ambprz.alwaysdata.net`.
- Vérification de la cohérence entre le code livré, le `README.md`, la présente fiche de revue de sprint et les journaux IA individuels.

## 3. Démonstration

**💻 Pôle DEV**
- **Ce qui a été montré :** parcours complet avec sélection parmi 11 communes, 5 cultures et 3 horizons ; 4 cartes KPI avec fourchettes `[min ; max]` ; bandeau de verdict coloré ; 4 courbes Chart.js multi-horizons avec seuils critiques ; carte interactive Leaflet avec animation 2020 → 2049 et matrice Nord → Sud ; parcours RGPD complet (bandeau Accepter/Refuser, mode anonyme vérifié, page `/mentions-legales` et effacement avec toast) ; page d'erreur `404` personnalisée et encaissement sans crash d'un timeout Open-Meteo.
- **Retour / remarques :** graphiques autonomes et lisibles sans explication orale ; la carte animée et la matrice Nord → Sud mettent clairement en évidence l'évolution de la viabilité d'ici 2050.

**📊 Pôle DATA**
- **Ce qui a été montré :** cohérence agronomique des 4 indicateurs sur les 3 horizons (ex. dégradation du bilan hydrique et hausse du stress thermique à l'horizon `2040-2049`, risque de gel printanier quasi nul en plaine océanique mais présent en altitude à Briançon).
- **Retour / remarques :** chaîne fonctionnelle validée de bout en bout pour le rendu J4.

## 4. Obstacles & décisions

- **Obstacles rencontrés :**
  - **Timeouts Open-Meteo (`Read timed out` sur `customer-climate-api.open-meteo.com`) :** les séries journalières CMIP6 sur 11,5 ans × 2 modèles dépassaient parfois le timeout initial de 10 s, et `requests` encapsulait certains timeouts de lecture en `ConnectionError`.
  - **Cache de secours inopérant :** `lire_cache()` supprimait le fichier expiré (> 24 h) avant l'appel API, empêchant `lire_cache_secours()` de prendre le relais en cas de panne Open-Meteo.
  - **Lisibilité des graphiques Chart.js :** les courbes ne recevaient initialement qu'un seul horizon (1 point au lieu d'une courbe), les légendes des seuils restaient figées à `0` et les étiquettes hautes chevauchaient la légende.
  - **Doublon dans `mentions_legales.html` et navigation clavier :** la section RGPD apparaissait en double lors de l'intégration du consentement, et `display: none` sur les radios d'horizon bloquait la navigation au clavier (`Tab`).
- **Décisions prises :**
  - **Double filet de sécurité API :** passage du timeout à `(5, 25)` avec 1 retry automatique, reclassement explicite des `Read timed out`, conservation du cache expiré pour le repli disque, et ajout d'un repli final sur MySQL (`bdd_secours`) afin que l'application reste utilisable même si Open-Meteo ne répond pas.
  - **Activation des courbes multi-horizons et de la carte Leaflet alimentée par la BDD :** requêtes SQL dédiées (`lire_faits_evolution`, `lire_faits_carte`) sans appel API supplémentaire, marges dynamiques (`grace: '15%'`) et bornage des étiquettes pour des graphiques propres.
  - **Conformité RGPD sans blocage (*no cookie wall*) :** choix assumé de ne pas ajouter d'authentification utilisateur (minimisation des données), tout en rendant le refus du cookie de session pleinement fonctionnel (enregistrement sous `'anonyme'`).

## 5. Indicateurs

- **Avancement vs prévu :** `100 %` (périmètre fonctionnel, visuel, robustesse et RGPD du J4 achevé)
- **🌱 Usage IA sur le sprint :** `Non mesurable` (Journal IA individuel tenu à jour avec prompts, éléments conservés/modifiés/rejetés et justifications techniques)

## 6. Plan du prochain sprint

- **Priorités de clôture :**
  - Aucun sprint technique supplémentaire prévu : finaliser le déploiement sur AlwaysData, vérifier les captures de recette en production et poser le tag Git `jalon-4`.
  - Assembler **une archive `.zip` unique** conforme aux exigences (livrables `DEV/`, `DATA/`, `Commun/`, sans `.env`, `venv/`, `__pycache__/` ni `data/cache/`).
- **Répartition DEV / DATA :**
  - **DEV :** pousser la dernière version sur Git, exécuter `git pull` + redémarrage WSGI sur AlwaysData, vérifier la carte, le RGPD et la page 404 en prod.
  - **DATA :** confirmer la présence et la mise à jour des livrables DATA dans l'archive finale.

## 7. Point d'équipe

- **Ce qui a bien marché :**
  - La réactivité face aux incidents réels (timeouts Open-Meteo, bugs de cache et chevauchements graphiques) transformés en mécanismes durables de résilience.
  - L'architecture en étoile + cache disque, qui a permis d'ajouter les courbes multi-horizons et la carte Leaflet 2050 sans alourdir les appels externes.
- **À améliorer (collaboration, méthode) :**
  - Préparer la checklist d'assemblage de l'archive finale et vérifier les synchronisations `README` / `TRAME-REVUE-SPRINT` plus tôt avant l'échéance.
  - Clarifier dès le début du sprint les points à périmètre ouvert du sujet (ex. authentification applicative vs navigation sans compte).
