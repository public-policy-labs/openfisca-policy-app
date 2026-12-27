# Contrat « Cas types » du socle (openfisca-policy-app)

> Brouillon du 18/12/2026 (questions Q1-Q4 en fin de document). **Implémenté le 18/12/2026 avec les options
> recommandées ; options validées par l'utilisateur et publiées dans la v0.9.0** :
> `openfisca_policy_app/engine/typical_households.py` (contrat, vérifications, mécanique),
> `openfisca_policy_app/shiny/typical_households.py` et `shiny/www/typical_households.js` (panneau),
> adaptateur jouet `tests/fake_typical.py`.
> Décision de départ : option C (17/12/2026) — contrat et partie générique du panneau au socle, implémentés par
> openfisca-ceq-afrique-ouest pour le Sénégal, le Mali et la Côte d'Ivoire ; Tunisie migrée après le déploiement
> de lab-tunisia.

## 1. Objet

Un onglet « Cas types » générique : un ménage fictif, la cascade de ses revenus (waterfall), la même cascade le
long d'une grille de revenus d'activité (« vue de côté »), les taux moyen et marginal d'un tronçon de la cascade.
Le socle fournit l'interface et la mécanique (dépliage, tronçon, glissement côté navigateur, figures) ; le pays
fournit les ménages, le calcul et les libellés. Référence fonctionnelle : l'onglet tunisien
(`ceq-tunisie-shiny/src/ceq_tunisie_shiny/cas_types.py`, `www/cas_types.js`), dont les fonctions pures sont
reprises au socle, traduites en anglais comme le reste du code de policy-app.

## 2. Activation

Contrat **duck-typé**, comme `extra_panels` : la classe `Country` n'en dépend pas. L'onglet apparaît, avant
« À propos », si l'adaptateur a une méthode `typical_households` : en tête des panneaux du pays, ou (0.9.1) à la place
du repère `openfisca_policy_app.shiny.panels.TYPICAL_HOUSEHOLDS` si les panneaux du pays le contiennent (onglets
génériques masqués : le premier onglet est la page d'accueil ; la Tunisie garde son tableau de bord en tête). Le calcul (sans Shiny) vit dans
`openfisca_policy_app.engine.typical_households` (types et vérifications) ; l'interface dans
`openfisca_policy_app.shiny.typical_households` (+ `www/typical_households.js`).

## 3. Méthodes de l'adaptateur

| Méthode | Rend | Rôle |
|---|---|---|
| `typical_households(options, language)` | `dict[str, TypicalHousehold]` | cas proposés, dans l'ordre ; le premier est le défaut |
| `typical_household_fields(language)` | `tuple[Field, ...]` | champs de composition (formulaire « Composition ») |
| `typical_household(values, options)` | `TypicalHousehold` ou lève `ValueError` | cas construit depuis les champs saisis (validation pays) ; son `wage` est ensuite posé par le panneau (champ générique et curseur) |
| `typical_wage(options)` | `WageAxis` | grandeur qui varie sur la grille : libellé, unité, valeur de référence (SMIG…) |
| `typical_readings(language)` | `dict[str, str]` | lectures de la cascade (défaut : `{"ceq": …}`) |
| `typical_cascades(household, wages, options, reading, reform=None)` | `list[list[Step]]` | une cascade par point de `wages`, en UNE simulation |

Seules `typical_households`, `typical_household_fields`, `typical_household` et `typical_cascades` sont
obligatoires ; `typical_wage` et `typical_readings` ont un défaut (axe en unités monétaires sans référence,
lecture unique).

### Types (engine, dataclasses gelées)

- `TypicalHousehold(label, values: dict, wage: float)` — `values` : valeurs des champs (clés de `Field.key`),
  opaques pour le socle ; `wage` : montant de la grandeur variable du cas (curseur). Le socle compare deux cas par
  `values` arrondies (cas prédéfini reconnu ou « personnalisé d'après … »).
- `Field(key, label, kind, default, choices=None, min=None, max=None, step=None, help=None)` — `kind` :
  `number` | `integer` | `checkbox` | `select` | `radio` | `text`. Le socle rend le formulaire et le remplit
  à la sélection d'un cas ; aucune logique pays dans le socle.
- `WageAxis(label, unit, reference=None, reference_label=None, default_max=10, period="month")` — ex. Sénégal :
  « Salaire brut mensuel de la personne de référence », `FCFA/mois`, `reference` = SMIG mensuel, libellé « SMIG ».
  Sans `reference`, la grille s'exprime en unités monétaires (`default_max` en devise).
- `Step(key, label, amount, measure="relative", imputed=None, components=())` — montant **annuel du ménage**, en
  devise ; `measure` : `absolute` (point de départ), `relative` (marche), `total` (revenu, cumul repris) ;
  `imputed` : `None` (calculé par la législation) ou texte court de la méthode (« ménages semblables de
  l'enquête ») ; `components` : sous-marches (`Step`) dépliables au clic.
  `label` et `imputed` peuvent être des clés du catalogue du pays : le panneau les traduit par
  `Country.label(texte, langue)` (une clé inconnue est rendue telle quelle), d'où des cascades sans langue.

## 4. Invariants (vérifiés par `check_cascade`, utilisable dans les tests des pays)

1. Une cascade commence par une marche `absolute` ; tout revenu (`total`, ou `absolute`) a un libellé unique.
2. Les composantes d'une marche somment à son montant (à 0,5 unité près) ; récursif.
3. **Calculé puis imputé** : les marches calculées vont jusqu'au revenu disponible (dernier `total` sans marche
   imputée avant lui) ; toute marche après lui est imputée (`imputed` non nul) ou un `total`. Aucune marche
   imputée avant le revenu disponible.
4. Toutes les cascades d'une grille ont la même suite de clés (les marches nulles restent présentes, montant 0) :
   condition du glissement sans aller-retour serveur.
5. Le cas lui-même est un point de la grille quand son montant y tombe ; sinon le socle demande une grille d'un
   point (`wages=[household.wage]`).

## 5. Comportement générique du panneau (repris de la Tunisie)

- Bandeau : millésime / variante (`Country.variants`), cas, bouton « Composition », lecture, tronçon « De »/« À ».
- Waterfall : dépliage au clic, « Tout replier », marches nulles masquées sauf si non nulles ailleurs sur la
  grille, pastilles des revenus (masquables), marches imputées hachurées et signalées dans le tableau.
- Vue de côté : courbes des revenus et aires des instruments, montants ou % du revenu de départ ; salaire maximal
  en multiples de la référence ; curseur aligné sur l'axe de la figure et synchronisé (glissement et survol côté
  navigateur sur les points précalculés, sans simulation).
- Taux moyen et marginal du tronçon De → À ; **« À » ne va jamais au-delà du revenu disponible** (marches
  imputées exclues : leurs sauts viennent du changement de ménages semblables, pas de la législation).
- Tableau des marches et notes : méthode d'imputation (texte `imputed`), avertissements de `Country.warnings`.
- Textes génériques dans le catalogue du socle (fr, en, es depuis 0.10.0) ; libellés des cas, champs et marches fournis par le pays
  dans la langue demandée.

## 6. Hors périmètre de v0.9.0 (backlog)

- ~~Superposition réforme / référence dans le panneau~~ : **en partie fait en 0.10.0** — bloc « Réforme » (paramètres
  de `Country.parameter_sections`, mêmes champs, validation et classe `Reform` que l'onglet réforme, sans enquête ;
  un pays s'en retire par `typical_reform = False`) ; le cas est calculé sous le droit en vigueur et sous la réforme
  (un point, `wages=[household.wage]`) et le **tableau** montre droit en vigueur / réforme / écart
  (`compare`, alignement par chemin de marche). Reste : la réforme dans la cascade (waterfall superposée ou en
  écart), dans la vue de côté (grille entière sous réforme : coût d'une seconde grille) et dans les taux ;
- revenus non salariaux variables sur la grille (l'axe reste un revenu d'activité de la personne de référence,
  libellé libre : un pays peut y mettre un revenu agricole ou d'indépendant) ;
- export du cas (CSV, situation OpenFisca).

## 6 bis. Écarts de l'implémentation par rapport au brouillon

- La lecture par défaut a pour libellé `"ceq"`, traduit par le socle (« Concepts CEQ ») ; un pays qui fournit
  `typical_readings` peut renvoyer `"ceq"` comme libellé pour garder la traduction du socle.
- Les variantes proposées sont `Country.variants` ; le sélecteur est masqué s'il n'y en a qu'une (idem lecture).
- « En % » de la vue de côté : en % du premier revenu de la cascade (le revenu de départ), non du « revenu de
  marché » tunisien.
- Les taux : si « À » est au-delà du revenu disponible (dernier revenu avant la première marche imputée), le socle
  le ramène au revenu disponible et l'indique sous la figure (`rate_target`).
- Cache des grilles par (variante, lecture, cas sans salaire, maximum), 16 entrées, dans la session.

## 6 ter. Mode simulateur (gabarit de simulateur individuel)

Décision de l'utilisateur (21/12/2026, plan `docs/plan-gabarit-simulateur.md`) : un **simulateur individuel** est ce
même onglet, servi seul dans une app publique, où la personne saisit sa propre situation. Il n'y a **ni contrat séparé
ni calcul nouveau** : tout adaptateur qui implémente le présent contrat a déjà son simulateur, au déploiement près.

Ce qui change par rapport à l'onglet d'un lab :

- **App autonome** : `create_simulator_app(country)` / `python -m openfisca_policy_app.simulator` ; onglets « Cas
  types » et « À propos » seulement (ni onglets génériques, ni panneaux du pays, ni bloc « Données », ni calcul
  d'enquête) ; « À propos » ne montre ni enquête ni empreinte de données.
- **Formulaire « Composition » ouvert d'emblée** et cas **« personnalisé »** sélectionné par défaut (champs préremplis
  avec le premier cas du pays) ; les cas prédéfinis restent proposés comme exemples.
- **Aucune donnée servie** : un simulateur est public, sans Keycloak (accord hébergeur requis pour le servir sans
  oauth2-proxy). Les marches `imputed` restent permises mais l'adaptateur doit pouvoir calculer sans microdonnées
  (`POLICY_APP_MICRODATA=0`).
- Langues, RTL, réforme du bloc « Réforme » (si `typical_reform` n'est pas `False`) : inchangés.

Options facultatives, chacune une étape ultérieure (aucune obligatoire pour un pays) :

- **saisie par le net** (étape 2) : bissection générique sur la grille pour trouver le salaire dont un revenu donné de
  la cascade vaut le montant saisi ; le pays peut nommer le revenu cible ;
- **mensuel / annuel, par personne** (étape 3) : bascule d'affichage, les `Step` restent annuels du ménage ;
- **références légales par marche** (étape 4) : champ facultatif `Step.reference` (libellé, url, date) affiché dans le
  tableau des marches ; registre des désaccords (`Country.disagreements()` facultatif) sous « À propos » ;
- **déploiement** (étape 5) : `LAB_APP=simulator` dans `lab.env` choisit le module lancé.

## 7. Questions à trancher (avec options et recommandation)

**Q1. Formulaire de composition : déclaratif (`Field`) ou UI fournie par le pays ?**
- (a) Déclaratif (recommandé) : aucun Shiny dans les adaptateurs, formulaire homogène entre pays, remplissage et
  comparaison des cas génériques. Limite : pas de champ exotique (l'âge des enfants reste un champ texte validé
  par le pays, comme en Tunisie).
- (b) UI et lecture des champs fournies par le pays : souplesse totale, mais Shiny dans chaque adaptateur et
  synchronisation cas ↔ champs à refaire par pays.
- Ferait changer d'avis : un besoin de champ dépendant (liste de membres de taille variable) dans un pays.

**Q2. Marches : dataclasses `Step` ou dicts ?**
- (a) Dataclasses en entrée du contrat, dicts en interne (recommandé) : contrat typé et documenté, mécanique
  tunisienne (dicts) reprise sans réécriture.
- (b) Dicts partout : zéro conversion, mais contrat implicite.

**Q3. Où vit l'imputation ?**
- (a) Chez le pays, marches marquées `imputed` (recommandé, option C) : chaque base d'enquête a ses variables ;
  le socle ne fait qu'afficher et exclure des taux.
- (b) Imputation générique au socle (voisins par composition et revenu disponible sur `Scenario`) : mutualisée,
  mais suppose des variables communes (composition, sexe) que les bases n'ont pas sous les mêmes noms.
- Ferait changer d'avis : trois pays implémentant le même algorithme mot pour mot → le remonter au socle (v0.10).

**Q4. Signature : grille en une simulation (`typical_cascades(household, wages, …)`) plutôt qu'un appel par
point ?** Recommandé : oui (101 points en une simulation, comme la Tunisie ; un appel par point coûte
~100 constructions de simulation).
