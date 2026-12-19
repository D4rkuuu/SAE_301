# 🔁 Revue de sprint — Équipe `8` — Sprint n° `2`

- **Période :** `[du 02/12/2026 au 20/12/2026]`
- **Présents :** `[Adrien Roj | Lloyd Poncet | Emmanuel Appiah | David Zhou | Akram Ben Abdallah]`

## 1. Objectifs prévus pour ce sprint

- **Activer les 4 indicateurs et le verdict (DEV + DATA) :** Afficher la maturité GDD, le risque de gel, le stress thermique et le bilan hydrique, ainsi que le verdict multi-modèles avec gestion des désaccords et fourchettes d'incertitude (`±`).

- **Enrichir la restitution et les données (DEV + DATA) :** Ajouter de nouvelles communes, stabiliser la comparaison entre modèles (`MRI_AGCM3_2_S` et `EC_Earth3P_HR`) sur les 3 horizons (`2020-2029`, `2030-2039`, `2040-2049`), et aligner les courbes/cartes côté DATA.

- **Renforcer l'ergonomie, la RGPD et la fiabilité (DEV) :** Intégrer le bouton de réinitialisation de session avec notification toast sur `/mentions-legales`, valider la page `404` personnalisée et maintenir le cache 24 h + la gestion d'erreurs.

- **Préparer la livraison finale J4 (Équipe) :** Mettre à jour le Journal IA, vérifier la production sur AlwaysData (`https://sae301ambprz.alwaysdata.net`), préparer l'archive `.zip` unique sans fichiers parasites et compléter cette fiche de revue de sprint.

## 2. Réalisé

**💻 Pôle DEV**
- Fait : affichage des 4 indicateurs agro-climatiques (`GDD`, `gel`, `stress thermique`, `bilan hydrique`) avec fourchettes d'incertitude (`±`) et bandeau de verdict multi-modèles ; refonte des 4 graphiques Chart.js en mode comparaison de modèles (seuils, repères `↑`/`↓` hors échelle, titres d'axes, décalage des labels) ; ajout de nouvelles communes (dont Clermont-Ferrand vérifiée en prod) ; bouton de réinitialisation de session + toast repositionné (`bottom: 90px`) sur `/mentions-legales` ; page `404` validée en production ; Journal IA mis à jour.
- En cours / non fait : aucun point bloquant côté DEV (le découpage fin des exceptions réseau a été écarté par arbitrage ; l'authentification applicative n'était pas activée dans le périmètre retenu).

**📊 Pôle DATA**
- Fait : consolidation des 4 indicateurs et des règles de verdict (`VIABLE`, `A_RISQUE`, `NON_VIABLE`) sur les deux modèles climatiques et les 3 horizons ; enrichissement du référentiel de communes ; alignement des livrables DATA (contrôle qualité, mesures RGPD, restitution cartes/courbes).
- En cours / non fait : à vérifier dans l'archive d'équipe la présence complète de tous les fichiers annexes DATA avant dépôt final.

👥 Intégration commune
- Validation en production sur AlwaysData (`https://sae301ambprz.alwaysdata.net`) des 3 horizons (`2020-2029`, `2030-2039`, `2040-2049`), des nouvelles communes (ex. Dijon et Clermont-Ferrand), des 4 graphiques comparatifs, de la page `404`, de la réinitialisation de session RGPD et de la cohérence Journal IA ↔ revue de sprint.

## 3. Démonstration

**💻 Pôle DEV**
- Ce qui a été montré : parcours complet en ligne sur AlwaysData avec sélection de commune (dont Clermont-Ferrand), culture et horizon (`2020-2029`, `2030-2039`, `2040-2049`), 4 KPI avec `±`, 4 graphiques de comparaison modèles, bandeau de verdict coloré, page `404` et réinitialisation de session avec toast.
- Retour / remarques : rendu clair, lisible et stable sur les captures de contrôle ; titres des graphes alignés sur la comparaison de modèles à l'horizon sélectionné.

**📊 Pôle DATA**
- Ce qui a été montré : valeurs cohérentes entre horizons (dont le passage en `Culture à risque` sur `2040-2049` selon la requête testée) et verdicts multi-modèles exploitables côté interface.
- Retour / remarques : chaîne fonctionnelle de bout en bout validée pour la clôture J4.

## 4. Obstacles & décisions
- Obstacles rencontrés :
  - **Faux positif de lecture sur le bandeau de désaccord :** une capture avec la barre `Ctrl+F` laissait apparaître `A_RNQUF` alors que la valeur réelle en base était `A_RISQUE`.
  - **Superposition visuelle du toast RGPD :** la notification de réinitialisation de session chevauchait initialement le pied de page / zone système.
  - **Risque de régression en fin de J4 :** les essais de courbe évolutive multi-horizons et de courbe annuelle (`2030-2039`) impliquaient des changements de schéma/requêtes lourds pour un gain marginal face aux moyennes décennales.
- Décisions prises :
  - **Conservation du mode comparaison de modèles :** rejet du maintien de la bascule multi-horizons et refus d'une modification SQL/API pour une courbe annuelle afin de protéger la stabilité de la démo J4.
  - **Ajustement ergonomique minimal :** conservation des dimensions du toast et remontée à `bottom: 90px` (rejet d'un agrandissement jugé trop intrusif).
  - **Arbitrage sur la gestion d'erreurs API :** rejet d'un découpage détaillé supplémentaire des exceptions réseau dans `controllers/api_client.py` à ce stade, le cache 24 h et la gestion actuelle couvrant le besoin J4.

## 5. Indicateurs
- Avancement vs prévu : `100%` (périmètre J4 DEV/intégration validé)
- 🌱 Usage IA sur le sprint : `Non mesurable` (Journal IA tenu à jour avec prompts nettoyés, statuts gardé/modifié/rejeté et justifications)

## 6. Plan du prochain sprint
- Priorités :
  - Aucun sprint technique supplémentaire prévu : clôturer la **soutenance / démonstration** et archiver le dépôt final.
  - Assembler **un seul `.zip` par équipe** contenant les livrables DEV, DATA, la fiche de revue de sprint et le Journal IA, sans `.env`, `__pycache__` ni fichiers de cache inutiles.
- Répartition DEV / DATA :
  - **DEV :** vérifier le `git status` / archive propre, conserver les preuves de prod (captures horizons, commune ajoutée, 404, RGPD) et préparer la démo live.
  - **DATA :** confirmer l'inclusion des cartes/courbes, du contrôle qualité et des éléments RGPD dans le zip global.

## 7. Point d'équipe
- Ce qui a bien marché :
  - La discipline d'arbitrage en fin de sprint (refus des refontes risquées, validation rapide sur l'URL AlwaysData, preuves visuelles partagées).
  - La mise à jour continue du Journal IA (incluant les rejets et faux positifs, ce qui renforce la crédibilité de la démarche).
- À améliorer (collaboration, méthode) :
  - Faire un check-list commun du `.zip` (exclusions + pièces DATA/DEV) plus tôt avant l'heure limite de rendu.
  - Clarifier en amont avec l'encadrement les attentes exactes sur les points optionnels/ambigus du barème (ex. authentification vs session anonyme).