# Ce que PolicyEngine a et que nous n'avons pas (encore)

Relevé du 14/12/2026, après lecture de policyengine.org, de la documentation de `policyengine.py`, de son
article JOSS (`paper.md`, mai 2026) et du README de `policyengine-app-v2`. Statut de chaque constat :
**vu** = lu sur leurs pages ce jour ; **mémoire** = connu par ailleurs, non revérifié ce jour.

## Position

PolicyEngine a beaucoup de moyens (équipe, financements, outils web) ; son application de référence couvre
deux pays (US, UK), sur des enquêtes « améliorées » et calées sur des cibles administratives (CPS, FRS).
Ses autres modèles pays (Canada, Israël, cités dans la description de `policyengine-core`) sont moins avancés.

Notre terrain est différent : les pays à faible revenu (Tunisie, Sénégal, Mali, Côte d'Ivoire, puis
d'autres), où l'outillage interactif ouvert est rare. À notre connaissance (non vérifié de façon
systématique), aucun outil interactif ouvert n'y simule l'incidence sur des microdonnées d'enquête. Les
études CEQ existent, mais en Stata, ponctuelles et sans interface. Notre point fort, ce sont les données :
enquêtes officielles (ENBCV, EHCVM, TaxeIneq), concepts de revenu CEQ, réplication des études de la Banque
mondiale contre leur oracle, provenance stricte (fiche d'identité du jeu, empreintes, rails `wb` / `legal`).
Ces données ont leurs limites (millésimes anciens, comme le Sénégal 2011, imputations, pas d'oracle hors
Tunisie), et l'app doit les montrer.

Sur tout le reste (interface, documentation du modèle, reproductibilité exposée, API), nous sommes en
retard. La liste ci-dessous dit ce qu'il faut rattraper. Le principe : rattraper ce qui met nos données
en valeur avant le confort d'usage, et ne pas copier ce qui demande leurs moyens sans servir notre terrain.

Rappel de ce que nous avons (0.2.0) : contrat `Country`, réforme paramétrique en dictionnaire plat
`{"chemin.parametre": valeur}` validée, agrégats, Gini et pauvreté, déciles, variantes (rails),
sections de paramètres éditables, avertissements, export JSON, empreinte du jeu, catalogue de libellés
multilingue.

## A. Ce qui met nos données en valeur (priorité 1)

| # | Fonction | Chez PolicyEngine | Chez nous | Pourquoi c'est prioritaire |
|---|---|---|---|---|
| A1 | **Page « Validation »** : nos agrégats face à la référence (oracle Banque mondiale, recettes fiscales exécutées, effectifs de l'enquête) | Menu « Model » → Validation, Calibration ; diagnostic de calage public (vu) | Contrôles dans les dépôts pays (tests, notes), invisibles dans l'app | C'est notre avantage : le montrer dans l'app, écart par écart, avec ses limites |
| A2 | **Page « Données »** : chaîne de construction (enquête source → builder → jeu), effectifs, poids, concepts CEQ | Menu « Model » → Data, Pipeline (vu) | **Fait (0.22.0, LAB-14)** : page « Données » (enquête, chaîne de construction, échantillon, effectifs, concepts) ; crochets `data_manifest`, `data_description` | Même raison ; réutiliser la fiche d'identité (`depot_donnees` côté Tunisie) |
| A3 | **Couverture du modèle** : quels prélèvements et transferts sont simulés, imputés, repris de l'enquête ou absents | Menu « Model » → Rules coverage (vu) | Avertissements libres (`warnings`) | Dire honnêtement ce que la base couvre ; crochet `coverage()` structuré |
| A4 | **Lien vers les guides** (public-policy-guides) pour chaque paramètre et dispositif : texte, date d'effet, référence au Journal officiel | Pages Parameters / Variables avec historique et références (vu pour le menu ; mémoire pour le contenu) | Aucun lien | Les guides existent déjà ; il suffit d'un lien par paramètre (métadonnée `reference`) |
| A5 | **Version figée modèle + données + outil** affichée et téléchargeable avec chaque résultat | « Release bundles », « Execution receipts / Run records » pour citer et vérifier un calcul (vu) | Empreinte du jeu et versions dans l'onglet À propos ; clé de cache | Rendre chaque résultat citable : joindre les versions et l'empreinte à l'export |

## B. Analyse de réforme (priorité 2)

| # | Fonction | Chez PolicyEngine | Chez nous |
|---|---|---|---|
| B1 | **Ménages types** : calcul pour un ménage décrit à la main, même réforme que la population | `calculate_household` avec le même dictionnaire de réforme (vu) | **Fait** : contrat Cas types (`docs/cas-types-contrat.md`), bloc Réforme propre, aux mêmes champs et à la même classe `Reform` que l'onglet Réforme (0.10) ; six pays (sn, ml, ci, py, ma, tn) |
| B2 | **Gagnants et perdants** par décile (part des ménages qui gagnent / perdent plus de x %) | Sortie `IntraDecileImpact` (vu) | **Fait** : part des gagnants, perdants et inchangés par décile (0.3), dont gain ou perte de plus de 5 % (0.19, LAB-16) |
| B3 | **Sorties typées** réutilisables hors de l'interface (agrégat, variation d'agrégat, impact par décile) | `Aggregate`, `ChangeAggregate`, `IntraDecileImpact`, `economic_impact_analysis()` (vu) | Tableaux construits dans `SimulationResult` ; à typer pour les comparer aussi à l'oracle |
| B4 | **Analyse par région** (et par groupe : milieu, âge, sexe du chef) | « Regional analysis » (vu) | Rien ; les enquêtes ont pourtant région et milieu |
| B5 | **Réformes structurelles** (ajouter ou retirer un dispositif), pas seulement des valeurs de paramètres | Réformes structurelles annoncées dans l'article JOSS (vu) | Paramétrique seulement |
| B6 | **Recherche dans tous les paramètres** plutôt qu'une liste choisie | Éditeur de paramètres complet (mémoire) | `parameter_sections` choisies par le pays |
| B7 | **Effets de comportement** (offre de travail, élasticités) appliqués après la réforme statique | Optionnels, documentés (vu) | Aucun ; à garder comme report, à documenter comme limite |
| B8 | **Plusieurs années** (fenêtre budgétaire, projection) | Mémoire | Année de l'enquête seulement (projection : crochet pays à concevoir) |
| B9 | **Graphiques prêts à publier** (PNG/CSV de chaque graphique) | « Visualisation utilities » (vu) | Graphiques matplotlib non exportables |

## C. Partage, comptes, accès (priorité 3)

| # | Fonction | Chez PolicyEngine | Chez nous |
|---|---|---|---|
| C1 | **Réforme partageable par URL** et réimportable | Mémoire | Export JSON seulement, pas d'import |
| C2 | **Réformes et rapports enregistrés** par utilisateur | Comptes (Auth0), stockage par l'API ; sans compte, dans le navigateur (vu) | Rien ; Keycloak donne déjà l'identité, il manque le stockage |
| C3 | **Calcul en tâche de fond** avec file d'attente et résultats conservés | API qui crée simulations et rapports (vu) | Calcul dans le processus serveur, cache mémoire de 8 résultats (limite connue de 0.2) |
| C4 | **API publique** et paquet Python pour l'analyste | API, `policyengine.py` documenté, exemples (vu) | Moteur Python utilisable, non documenté comme API ; pas de service HTTP |
| C5 | **« Reproduire en Python »** : le code qui refait le résultat affiché | Mémoire | Rien ; facile à produire depuis le dictionnaire de réforme et les versions |
| C6 | **Contrôle de divulgation** des résultats tirés de microdonnées non publiques (taille minimale des cellules) | « Disclosure control » (vu) | **Fait (0.21.0, LAB-12)** : chiffre calculé sur moins de 10 ménages masqué, avec masquage secondaire ; seuil par pays (`min_cell_size`) ou au déploiement (`POLICY_APP_MIN_CELL_SIZE`) ; voir `engine/disclosure.py` |
| C7 | **Assistant conversationnel** (« Ask ») dans l'espace de travail | Vu (README v3) | Rien ; non prioritaire |

## D. Site et diffusion (hors app, à voir avec public-policy-guides)

| # | Fonction | Chez PolicyEngine | Chez nous |
|---|---|---|---|
| D1 | Site vitrine distinct de l'app (recherche, notes, citations, « qui nous utilise ») | `website/` séparé de `calculator-app/` (vu) | Guides par pays ; pas de page commune aux apps |
| D2 | Notes d'analyse publiées avec leurs chiffres et leur version | Rubrique Research (vu) | Notes dans les dépôts, non publiées |
| D3 | Outils ciblés (une question, un calculateur) | ACA calculator, CliffWatch, etc. (vu) | Non prioritaire |
| D4 | Article logiciel citable (JOSS, DOI Zenodo) | Vu | À envisager pour openfisca-policy-app une fois l'interface stable |

## Ce que nous ne reprenons pas

- Le fork d'openfisca-core (`policyengine-core`, 2022) : nous restons sur openfisca-core, commun aux modèles pays.
- Une app ouverte sans authentification : nos microdonnées ne le permettent pas (voir C6).
- L'échelle de leurs modèles (US : plus de 95 000 paramètres, 5 500 variables, d'après leur README) : pas notre objectif.
- Ce qui demande une équipe produit (site vitrine riche, assistant conversationnel, nombreux micro-outils) :
  seulement si un partenaire le finance.

## Spécifique à notre terrain (PolicyEngine n'en a pas besoin)

- **Informalité et autoconsommation** : montrer ce qui est taxé ou non selon le circuit d'achat (marché,
  boutique) et le poids de l'autoconsommation, car ils déterminent l'incidence de la TVA dans ces pays.
- **Subventions énergie et alimentaires**, et passage à des transferts ciblés : les grandes réformes en
  discussion dans ces pays (crochet de cascade de prix, existant côté Tunisie).
- **Millésime ancien des données** : vieillissement (uprating) explicite et affiché, avec l'écart d'années.
- **Bilinguisme réel** (français / anglais, et arabe pour la Tunisie) : le catalogue existe, il faut le remplir.
- **Accès réservé** aux partenaires (Keycloak) et contrôle de divulgation (C6) : condition pour obtenir les
  données des instituts statistiques.

## Ordre proposé

1. A5 + C5 (versions jointes à l'export, code de reproduction) : peu coûteux, rend les résultats citables.
2. A1 + A2 (validation et données dans l'app) : notre avantage, s'appuie sur des contrôles qui existent déjà.
3. B1 (ménages types en crochet générique, depuis ceq-tunisie-shiny) et B2 (gagnants et perdants).
4. C6 (contrôle de divulgation) avant toute ouverture au-delà des partenaires.
5. C3 (calcul en tâche de fond), puis C1/C2.

Sources : <https://policyengine.org>, <https://policyengine.github.io/policyengine.py/>,
<https://raw.githubusercontent.com/PolicyEngine/policyengine.py/main/README.md>,
<https://raw.githubusercontent.com/PolicyEngine/policyengine.py/main/paper.md>,
<https://raw.githubusercontent.com/PolicyEngine/policyengine-app-v2/main/README.md>.
