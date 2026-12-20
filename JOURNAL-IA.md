# 📓 Journal d'usage de l'IA — Équipe `[nom de l'équipe]`

> **SAÉ 3.01 « Climat & Cultures »** — à tenir **au fil de l'eau**, versionné dans le dépôt Git, annexé au livrable final.
> Membres : `[Prénom NOM × 6]`

## Rappel express des règles
- L'IA est un **copilote, pas un sous-traitant**. 🔑 *« Si tu ne peux pas l'expliquer, tu ne peux pas le rendre. »*
- **Tout outil est autorisé** (Claude fourni, ChatGPT, Gemini, Copilot…) — **à condition d'être déclaré**.
- **Une ligne par usage significatif** (code/requête/texte intégré, debug qui change la solution, choix orienté, tests, refactor).
- **Nominatif** : chaque ligne identifie son auteur.
- **Jamais** de données personnelles dans les prompts.
- La colonne **Justification** est le cœur : *pourquoi* + ce que vous avez **vérifié / corrigé / testé**.

---

## ⌨️ Déclaration permanente — assistants ambiants

> **À remplir en J0, une fois pour toutes.** Un assistant d'autocomplétion (Copilot, Tabnine, IA intégrée à l'IDE…) produit des suggestions **en continu** : impossible de les journaliser une par une. On le déclare donc **globalement** ici.
> ⚠️ La règle d'or continue de s'appliquer : ce que vous intégrez, vous devez savoir l'expliquer.

| Équipier | Outil ambiant utilisé | Où (IDE / éditeur) | Depuis quand |
|---|---|---|---|
| `[Prénom NOM]` | *ex. GitHub Copilot* | *ex. VS Code* | *ex. 15/09* |
|  |  |  |  |
|  |  |  |  |

*Aucun assistant ambiant utilisé ? Écrivez-le explicitement : « Aucun » — une case vide n'est pas une déclaration.*

---

## Journal

| Date | Équipier | Outil/modèle | Tâche / contexte | Prompt (résumé) | Sortie IA | Gardé/modifié/rejeté | Justification (vérif. / correction / test) | Tokens (≈) |
|---|---|---|---|---|---|---|---|---|
| 12/10 | Léa | Haiku 4.5 | requête SQL des GDD | « somme des T° > 10 °C par culture et commune » | requête proposée | **modifié** | jointure fausse sur `Dim_Temps` corrigée ; index ajouté ; testée sur commune X → cohérent | ~1 900 |
|  |  |  |  |  |  |  |  |  |
|  |  |  |  |  |  |  |  |  |
|  |  |  |  |  |  |  |  |  |

*(Ajoutez autant de lignes que nécessaire.)*

| Date | Équipier | Outil/modèle | Tâche / contexte | Prompt (résumé) | Sortie IA | Gardé/modifié/rejeté | Justification (vérif. / correction / test) | Tokens (≈) |
|---|---|---|---|---|---|---|---|---|
| 25/09 | Akram | Gemini | Nettoyage et sourcing du référentiel cultures (`referentiel-cultures.csv`) | « Vérifie et normalise mon CSV de cultures avec des sources agronomiques fiables » | Table avec sources et données nettoyées | **modifié** | Rejet des données issues de Wikipédia. Remplacement par les sources officielles (ARVALIS, Terres Inovia, IFV). Conversion des intervalles textuels en scalaires stricts (INTEGER/DECIMAL) pour la BDD. | non mesurable |
| 28/09 | Akram | Gemini | Gestion de l'absence d'$ET_0$ dans l'API Open-Meteo Climate | « Comment calculer le bilan hydrique si l'API renvoie null pour ET0 ? » | Formule d'Hargreaves-Samani | **gardé** | Vérification de la méthode FAO-56. Formule retenue car elle ne nécessite que $T_{\min}$, $T_{\max}$ et la latitude (calcul de $R_a$ par DOY), évitant le recours au vent/rayonnement absent de l'API. | non mesurable |
| 02/10 | Akram | Gemini | Modélisation relationnelle et schéma en étoile | « Fais-moi un schéma en étoile avec les dimensions et l'API Open-Meteo » | Diagramme schéma en étoile et structure SQL | **modifié** | Exclusion de l'API Open-Meteo des tables de dimensions (l'API reste un flux externe transitoire non persisté). Suppression du couplage direct culture-commune dans `commune.csv` pour respecter la 1NF. | non mesurable |
| 05/10 | Akram | Gemini | Cadrage du contrat d'interface et du jeu d'essai J1 | « C'est quoi les séries test et que doit contenir le livrable J1 ? » | Spécification DEV/DATA et structure du jeu d'essai `series-test.csv` | **gardé** | Format d'échange aligné sur les sorties brutes de l'API. Vérification des cas limites nécessaires au test unitaire des règles de calcul (gel printanier, plafonnement maïs à 30 °C). | non mesurable |
| 17/10 | Akram | Gemini | Suivi du projet & validation des documents selon ce qui est demandé |  pdf + "Est-ce que le document est conforme au J2 | Oui parfaîtement conforme mais il manque quelques points à préciser comme l'extrait de code du teste_des_indicateurs avec le fichier series_test.csv. | J'ai mis l'extrait de code et c'est validé | Il faut montrer une partie du travail de conception | non mesurable |
| 17/10 | Akram | Claude | Aide à la rédaction du document de conception du pôle DATA. | Envoie au modèle les documents et les travaux sur la conception de la base de données + Schéma + le documents d'avencement du projet Pôle DATA | Word détaillé sur la conception du projet | Ce qui n'allait pas : n'est pas minimaliste, met des choses en trop, (propre analyse de l'IA selon aucun travaux fait). | prompte de réctification selon ce que je lui ai dit et envoyé en aucun cas faire ça propre analyse | Non mesurable |
| 20/12 | Akram | Gemini | Refactorisation du rendu cartographique en contrôleur Flask | Proposition de `controllers/carte_controller.py` et allègement des `test_carte_*.py` | Blueprint Flask, `tracer_carte_figure()`, routes `/carte` et `/api/carte.png` | **modifié** | Centralisation validée sur le principe ; à ajuster pour supprimer le double codage contradictoire (contour vs verdict) et corriger les chevauchements d'étiquettes. | non mesurable |
| 20/12 | Akram | Gemini | Audit visuel des cartes PNG (`bilan_hydrique_mm`, `gdd_cumul_moyen`, `nb_jours_gel`, `nb_jours_stress_th`) | Captures cartes + « les nuances ne sont pas cohérentes » | Diagnostic (légende vs bordures, `REVERSE_CMAP`, centrage `0` via `TwoSlopeNorm`, arbitrage d'architecture) | **gardé** | Confirmé visuellement sur les exports `EC_Earth3P_HR` et `MRI_AGCM3_2_S` : arbitrage retenu avant régénération finale des PNG. | non mesurable |
| 20/12 | Akram | Claude | Rédaction du document général du pôle DATA (Sprint 2) à partir de ma documentation Carte (Jalon 4) | Envoi de `documentation_carte_jalon_4.md`, des 4 scripts `test_carte_*.py` et des 8 cartes : « fais un md général pôle data avec ma partie et un commentaire pour mettre les autres parties ci-dessus » | `documentation_pole_data.md` : intro Sprint 2, flux de données, ma partie, tableau des scripts de test par indicateur, observations sur les cartes | **modifié** | Ma partie reprise telle quelle ; l'IA a ajouté des éléments non demandés (observations sur les cartes, rappel des objectifs). J'ai demandé de ne garder que les titres des autres parties (RGPD, contrôle qualité, courbes d'évolution, décalage des zones) : aucun contenu inventé pour les sections des autres membres. | non mesurable |
| 20/12 | Akram | Claude | Conversion du document pôle DATA en Word (`DATA.zip` → `.docx`) | « Je veux que tu fasses un Word dessus » | `documentation_pole_data.docx` (A4, sommaire, cartes légendées, code en police à chasse fixe) | **gardé** | Rendu contrôlé via export PDF (pages 1 à 9 : mise en page correcte). Sommaire à actualiser à l'ouverture dans Word ; commentaire de placement retiré du Word. Dernières pages (code, journal) non relues par l'IA : à relire avant rendu. | non mesurable |

---

## 🌱 Synthèse environnementale (à compléter pour le rendu final)

> Méthode et exemple de calcul : voir `poc-empreinte-ia.py`. Manier avec **esprit critique** (forte incertitude).

- **Total tokens** sur le projet : `[…]` (entrée : `[…]` / sortie : `[…]`)
- **Énergie estimée** : `[…]` Wh
- **CO₂e estimé** : `[…]` g
- **Équivalence parlante** : ≈ `[…]` (ex. m/km en voiture, via facteur ADEME)
- **Hypothèses retenues** : `[Wh/1k tokens, intensité carbone du réseau, modèle…]`
- **Périmètre de la mesure** : `[quels usages ai-je pu compter, lesquels non ?]`
  > ℹ️ La colonne **Tokens** n'est renseignable que pour le compte API fourni. Un usage sur ChatGPT, Gemini ou Copilot n'expose pas ses tokens : **écrivez « non mesurable »** dans la colonne et dites-le ici. Annoncer ce qu'on n'a **pas** pu mesurer fait partie d'une mesure honnête — c'est valorisé, pas pénalisé.
- **Discussion de l'incertitude** : `[pourquoi ces chiffres varient d'un facteur ~10 ?]`
- **Regard coût/bénéfice** : `[cet usage de l'IA en valait-il la peine ? où aurait-on pu être plus sobre ?]`
