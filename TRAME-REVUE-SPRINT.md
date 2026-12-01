# 🔁 Revue de sprint — Équipe `[nom]` — Sprint n° `[1 / 2]`

> **SAÉ 3.01 « Climat & Cultures »** — une fiche par revue (J3 et J4). À conserver dans le dépôt Git.

- **Période :** `[du 30/11/2026 au 1/12/2026]`
- **Présents :** `[Adrien Roj | Lloyd Poncet | Emmanuel Appiah | David Zhou]`

## 1. Objectifs prévus pour ce sprint

* **Brancher les données climatiques (DEV) :** Avoir un client API côté back-end opérationnel qui construit les requêtes, gère les erreurs et timeouts, et met les résultats en cache (avec expiration à 24 h).

* **Créer l'interface de sélection (DEV) :** Mettre en place la navigation de base permettant de choisir une commune, une culture et un horizon temporel.

* **Structurer et calculer un 1er indicateur (DATA) :** Peupler les tables de dimensions, valider une première requête en étoile et calculer au moins un indicateur réel (ex. maturité GDD) enregistré dans `Fact_Indicateur`.

* **Intégrer de bout en bout en ligne (DEV + DATA) :** Relier le formulaire au calcul et à la base de données afin qu'en choisissant une commune en ligne, l'application affiche un vrai indicateur calculé.

* **Déployer et sécuriser la prod (DEV + DATA) :** Déployer l'application sur AlwaysData avec les variables d'environnement (sans secrets dans Git) et gérer proprement les erreurs côté route.

* **Clôturer le sprint proprement (Équipe) :** Mettre à jour le journal IA, compléter la fiche de revue de sprint, tester le parcours complet en ligne et poser le tag Git `J3`.

## 2. Réalisé

**💻 Pôle DEV**
- Fait : client API Open-Meteo (requêtes, gestion des erreurs/timeouts, mise en forme conforme au contrat v1.9), cache JSON par hash avec expiration 24 h (TTL = 86400 s) et suppression automatique (`unlink`), formulaire alimenté dynamiquement depuis MySQL (`Dim_Commune`, `Dim_Culture`, `Dim_Horizon`), gestion de `id_session` (`flask.session` + `SECRET_KEY` en variable d'environnement), route `/mentions-legales`, gestion propre des erreurs côté Flask et déploiement sur AlwaysData avec identifiants BDD en variables d'environnement.
- En cours / non fait : aucun (tout ce qui était prévu pour le DEV sur le J3 est terminé).

**📊 Pôle DATA**
- Fait : peuplement des tables de dimensions (`Dim_Commune`, `Dim_Culture`, `Dim_Horizon`, `Dim_Modele`) sur la base AlwaysData, validation de la requête en étoile (jointure dimensions + `Fact_Indicateur`), calcul de l'indicateur de maturité (GDD cumulé moyen) sur les deux modèles climatiques (`MRI_AGCM3_2_S` et `EC_Earth3P_HR`) et insertion dans `Fact_Indicateur`.
- En cours / non fait : aucun (tout ce qui était prévu pour la DATA sur le J3 est terminé).

👥 Intégration commune
- Sélection d'une commune, d'une culture et d'un horizon depuis le formulaire relié à MySQL, récupération/mise en cache des données Open-Meteo (avec expiration à 24 h), calcul de la maturité GDD sur les deux modèles climatiques et écriture dans `Fact_Indicateur`, puis restitution en ligne sur AlwaysData (`https://sae301ambprz.alwaysdata.net`) avec gestion propre des erreurs, route `/mentions-legales` et tag Git `J3` posé.

## 3. Démonstration

**💻 Pôle DEV**
- Ce qui a été montré : formulaire alimenté dynamiquement depuis MySQL, appel Open-Meteo avec mise en cache JSON (TTL 24 h et suppression des fichiers expirés), gestion de `id_session`, affichage de l'indicateur GDD, route `/mentions-legales`, gestion propre des erreurs et application accessible en ligne sur AlwaysData.
- Retour / remarques : parcours fonctionnel en ligne avec cache mutualisé, gestion des erreurs et déploiement sans secrets dans Git déjà en place et vérifiés.

**📊 Pôle DATA**
- Ce qui a été montré : tables de dimensions peuplées sur MySQL AlwaysData, requête en étoile validée, calcul de la maturité GDD sur `MRI_AGCM3_2_S` et `EC_Earth3P_HR` et écriture des résultats dans `Fact_Indicateur`.
- Retour / remarques : chaîne de calcul et d'insertion validée ; les autres indicateurs sont déjà prêts et seront réintégrés/poursuivis au J4.

## 4. Obstacles & décisions
- Obstacles rencontrés :
  - **Sensibilité à la casse et schéma MySQL sous Linux (AlwaysData) :** ajustement des requêtes aux noms exacts des tables et colonnes (`Dim_Commune`, `Fact_Indicateur`, colonne `nom`) et conversion des types `Decimal` retournés par MySQL en `float` côté Python.
  - **Déploiement WSGI sur AlwaysData (*Bad Gateway*) :** ajout des dépendances manquantes dans `requirements.txt` (`pandas`, `numpy`, `mysql-connector-python`) et correction de la configuration du site (espaces devant les variables d'environnement et double slash dans le répertoire de travail).
  - **Débogage local et données de test en base :** un ancien processus Flask resté actif sur le port `5000` interceptait les requêtes (masquant les appels `POST /`), tandis que la présence de lignes de test insérées manuellement avec des `NULL` dans `Fact_Indicateur` laissait penser à un échec d'écriture.
  - **Écart de format sur le module GDD seul :** la version allégée envoyée par DATA en fin de sprint importait `matplotlib` (absent du serveur) et modifiait le format de retour attendu par `app.py` et `models/db.py`.
  - **Risque de doublons en base :** la présence initiale d'`id_session` dans la contrainte `UNIQUE` de `Fact_Indicateur` aurait multiplié les lignes identiques entre utilisateurs.
- Décisions prises :
  - **Unicité et cache mutualisé :** retrait d'`id_session` de la contrainte d'unicité (`UNIQUE (code_insee, id_culture, id_horizon, id_modele)`) avec requêtes `INSERT ... ON DUPLICATE KEY UPDATE`, et cache disque Open-Meteo partagé entre sessions.
  - **Sécurisation de la mise en production J3 :** conservation du moteur de calcul déjà intégré et fonctionnel sur AlwaysData (rejet du remplacement de dernière minute pour éviter de casser la prod) et limitation propre de l'affichage dans `templates/index.html` au seul GDD (masquage Jinja `{# ... #}` des 3 autres indicateurs et du verdict, bandeau laissé neutre et mentions « À venir (J4) »).
  - **Support clé API Open-Meteo :** ajout de `OPENMETEO_API_KEY` en variable d'environnement avec bascule automatique sur l'API publique gratuite si absente.
  - **Isolation du test local :** passage temporaire sur le port `5001` pour confirmer l'écriture/relecture sans doublon dans phpMyAdmin, puis retour à la configuration standard.

## 5. Indicateurs
- Avancement vs prévu : `100%`
- 🌱 Usage IA sur le sprint : `Non mesurable`

## 6. Plan du prochain sprint
- Priorités :
  - Activer et afficher les 3 indicateurs agro-climatiques complémentaires (**risque de gel**, **stress thermique**, **bilan hydrique**) ainsi que le **verdict global de viabilité** (avec gestion de la convergence/divergence entre modèles selon le principe de précaution).
  - Implémenter la **courbe du profil mensuel** (température, bande d'incertitude et bilan hydrique) dans `.section_courbe`.
  - Nettoyer la table `Fact_Indicateur` (suppression des lignes de test manuelles à `NULL`) et harmoniser définitivement le module DATA avec le serveur de production (sans dépendance graphique bloquante côté WSGI).
  - Finaliser les tests de bout en bout, l'ergonomie de l'interface et la préparation de la livraison finale (J4).
- Répartition DEV / DATA :
  - **DEV :** réactiver les 3 cartes KPI et le bandeau de verdict coloré dans `templates/index.html`, intégrer le graphique mensuel dans `.section_courbe`, peaufiner le CSS/responsive et valider les performances en production sur AlwaysData.
  - **DATA :** finaliser et valider les 4 indicateurs et règles de verdict sur l'ensemble des couples commune/culture/horizon, fournir les données mensuelles agrégées pour la courbe, nettoyer les données de test en base et enrichir le jeu d'essais.

## 7. Point d'équipe
- Ce qui a bien marché :
  - La définition claire du contrat d'interface et du schéma en étoile, qui a permis de relier l'ensemble de la chaîne (formulaire → API → calcul → MySQL → affichage) dans les délais.
  - Le pragmatisme à l'approche de l'échéance : privilégier la stabilité du MVP en production plutôt qu'une refonte risquée de dernière minute.
  - La rigueur sur la sécurité et le déploiement dès le Sprint 1 : aucun secret dans Git, variables d'environnement sur AlwaysData, cache disque 24 h et page `/mentions-legales` fonctionnelle.
- À améliorer (collaboration, méthode) :
  - Synchroniser plus tôt entre DEV et DATA toute modification de signature de fonction, de format de données ou d'ajout de bibliothèque Python avant intégration.
  - Prévenir l'équipe (et nettoyer après coup) lors d'insertions manuelles de lignes de test dans la base partagée AlwaysData afin d'éviter des fausses pistes au débogage.
  - Anticiper davantage la phase de recette en production et la rédaction des livrables de gestion de projet (revue de sprint, plan de continuité, vérification de l'archive `.zip`) pour réduire la charge le jour du rendu.