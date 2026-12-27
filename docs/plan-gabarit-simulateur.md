# Gabarit de simulateur individuel : plan (validé, révisé)

**Révision (utilisateur, 21/12 soir) : le simulateur est le rail « Cas types » avec sa cascade (waterfall)**, pas un
contrat séparé. On ne crée ni `engine/simulator.py` ni `Output` : un simulateur est une app publique qui ne montre que
l'onglet Cas types (contrat `docs/cas-types-contrat.md`), où la personne saisit sa propre situation (formulaire
« Composition ») et lit sa cascade, la vue de côté et ses taux moyen et marginal. Un pays qui a déjà un adaptateur
Cas types (Sénégal, Mali, Côte d'Ivoire, Paraguay, Maroc, Tunisie) a donc déjà son simulateur, au déploiement près.

## Étapes révisées (une PR chacune)

Avancement (27/12/2026) : étapes 0 et 1 faites (#37, #38, v0.18.0) ; **étape 6 faite** (morocco#4 : parité sur trois
cas calculés à la main, célibataire à 6 000 et 30 000 DH, couple avec deux enfants à 10 000 DH, et contrôle navigateur
du simulateur) ; étape 5 (mise en ligne) en attente de l'accord de l'hébergeur ; étapes 2, 3, 4 et 7 à faire (pour la 3, le tableau des
marches porte déjà une colonne mensuelle ; restent la bascule des figures et l'affichage par personne).

| # | Contenu | Effort | Acceptation |
|---|---|---|---|
| 0 | Section « Mode simulateur » dans `cas-types-contrat.md` (ce qui change, options facultatives ci-dessous) | S | relu |
| 1 | App autonome `python -m openfisca_policy_app.simulator` / `create_simulator_app(country)` : onglet Cas types seul + « À propos », sans enquête ni bloc données, formulaire « Composition » ouvert d'emblée, cas « personnalisé » par défaut | M | `test_shiny` ; fr/ar RTL ; `missing()` vide ; adaptateur jouet `tests/fake_typical.py` |
| 2 | Saisie par le net : bissection générique sur la grille (`typical_cascades`) pour trouver le salaire dont un revenu donné de la cascade vaut le montant saisi (choix du revenu cible par le pays, facultatif) | S-M | inversion testée sur l'adaptateur jouet |
| 3 | Affichage mensuel / annuel et par personne (les `Step` restent annuels du ménage) | S | bascule testée |
| 4 | Références légales par marche : champ facultatif `Step.reference` (libellé, url, date), affiché dans le tableau des marches ; registre des désaccords (`docs/gabarits/desaccords.md`, `Country.disagreements()` facultatif) sous « À propos » | S | `check_cascade` inchangé ; rendu testé |
| 5 | policy-lab-deploy : `LAB_APP=simulator` choisit le module lancé ; app sans données ⇒ publique, sans oauth2-proxy (accord hébergeur) | S-M | `deployer.sh morocco --verifier` ; HTTP 200 sans connexion |
| 6 | Pilote Maroc : adaptateur Cas types existant, cascade salarié (brut → cotisations → IR retenu à la source → net) | S | parité sur 3 cas vérifiés à la main |
| 7 | Tunisie : `tunisie-simulateur-impot` puis `paie` remplacés par le mode simulateur sur l'adaptateur Cas types tunisien (décision à prendre au moment venu) | M | mêmes montants que l'app actuelle |

Décisions inchangées : calcul local (pas d'API web en v1), figures plotly existantes du panneau (palette Okabe-Ito
recopiée de `socle.style`), openfisca-ceq reste en dépendance de base, apps sans données publiques sans Keycloak.

---

## Plan initial (contrat séparé, ABANDONNÉ le 21/12 soir ; gardé pour l'inventaire)


Décision du 22/12 (note du socle `docs/notes/propositions-remontee-tunisie-2026-12-22.md`, proposition 6) : le gabarit
vit dans `openfisca-policy-app`. Plan issu d'une exploration en lecture seule ; aucun code écrit, aucun test lancé.

## Inventaire

**Simulateurs tunisiens** `tunisie-simulateur-{impot,paie,pension,amen-social}` : même structure
(`app/{app.py,i18n.py,openfisca_client.py}`, `deploy/shinyapps/`, `.github/workflows/{ci,deploy}.yml`,
`docs/notes/desaccords.md`), environ 5 000 lignes dans `app/`. Propres à un dépôt : `graphs.py`, `baremes.py` (impot),
`reform.py` (amen-social), `Dockerfile.api`, `hf-space/` (paie).

Générique (copié d'un dépôt à l'autre) :
- client à deux modes (`OPENFISCA_MODE`) : `api` (POST `/calculate` sur `openfisca serve`) ou `local`
  (`SimulationBuilder.build_from_entities`) ; pas de FastAPI, l'« API web » est celle d'OpenFisca ;
- i18n `{clé: {fr, ar}}` + `t()`, RTL ;
- taux marginal par différence finie, inversion net → brut, comparaison d'années, références légales datées lues dans
  `metadata.reference` (`paie/references_legales`), version du moteur ;
- registre des désaccords (Cas / Écart / Texte / Décision ; le texte légal tranche) ;
- déploiement shinyapps.io (`rsconnect`), CI = tests YAML + pytest local.

Propre à la Tunisie : variables et entités, niveaux de saisie, liens vers le précis et le JORT, couleurs Primer.

**Déjà dans openfisca-policy-app 0.14.0** : séparation `engine/` (sans Shiny) / `shiny/`, `test_independence.py`,
extra `[shiny]`, rail « Cas types » (contrat duck-typé, `Field`, `Step`, `WageAxis`, taux moyen/marginal), catalogue
i18n avec `missing()`, `?lang=` fr/en/ar RTL, `Country.links(language)`. `deployer.sh` connaît `LAB_DONNEES=aucune`,
mais `lab.service.in` lance toujours `python -m openfisca_policy_app.shiny`.

## Architecture cible

- `engine/simulator.py` (sans Shiny ni httpx) : contrat duck-typé `simulator_fields(language)` (réutilise `Field`),
  `simulator_situation(values, year)`, `simulator_outputs(language)` ; type `Output(variable, label, period, kind,
  group, components)` ; fonctions `calculate`, `marginal_rate`, `invert` (bissection), `compare_years`,
  `legal_references(paths, year)`.
- `engine/backends.py` : `LocalBackend`, `WebApiBackend` (httpx importé paresseusement) ; choix par
  `POLICY_APP_BACKEND` / `OPENFISCA_API_URL`.
- `shiny/simulator.py` : formulaire généré, résultats, décomposition, figures ; onglet d'un lab si l'adaptateur porte le
  contrat, ou app autonome (`python -m openfisca_policy_app.simulator`).
- Figures plotly ; palette Okabe-Ito recopiée de `socle.style` en constantes, test d'égalité ignoré sans socle.
- Extra `[simulator]` = `[shiny]` + httpx ; les apps CEQ ne changent pas.
- Gabarit `docs/gabarits/desaccords.md` et `Country.disagreements()` facultatif, sous « À propos ».
- Déploiement : `LAB_APP=simulator` dans `lab.env` (policy-lab-deploy) choisit le module de `ExecStart`.

## Étapes (une PR chacune)

| # | Contenu | Effort | Acceptation |
|---|---|---|---|
| 0 | `docs/simulateur-contrat.md` (forme de `cas-types-contrat.md`) | S | questions tranchées |
| 1 | `engine/simulator.py` + adaptateur jouet `tests/fake_simulator.py` | M | taux marginal et inversion testés ; `test_independence` étendu |
| 2 | `engine/backends.py` | S | mêmes résultats local / API |
| 3 | `shiny/simulator.py` + extra + `__main__` | M-L | `test_shiny` ; fr/ar RTL ; `missing()` vide |
| 4 | Figures (tranches, taux) avec la palette | S-M | test palette = socle |
| 5 | Références légales datées + registre des désaccords | S | bonne référence selon la date |
| 6 | Pilote Maroc : IR salarié net ↔ brut | M | parité sur 3 cas vérifiés à la main |
| 7 | policy-lab-deploy : `LAB_APP` (+ workflow shinyapps-type si public) | S-M | `deployer.sh morocco --verifier`, HTTP 200 |
| 8 | Migration de `tunisie-simulateur-impot` | M | mêmes montants que l'app actuelle |

Pilote : le Maroc (adaptateur existant, sans données, trilingue) ; la migration tunisienne sert ensuite de test de parité.

## Décisions (utilisateur, relais du 21/12 soir : recommandations suivies)

1. ~~Contrat séparé des Cas types~~ → révisé : **le rail Cas types lui-même** (voir en tête).
2. Calcul local par défaut, API web d'OpenFisca facultative, pas de FastAPI en v1.
3. Figures plotly, palette Okabe-Ito recopiée de `socle.style` et testée.
4. **Hébergement : une policy app sans données associées au modèle est publique, sans Keycloak** (cas du simulateur
   pilote Maroc) ; Keycloak reste pour les labs qui chargent des microdonnées. À traduire dans policy-lab-deploy
   (`LAB_DONNEES=aucune` ⇒ pas d'oauth2-proxy) ; prévenir l'hébergeur (Emmanuel) avant la première exposition publique.
5. Dépôts tunisiens : migrer `impot` puis `paie` ; attendre pour `pension` et `amen-social`.
6. `openfisca-ceq` reste en dépendance de base en v1.

## Lacunes

Non lus en détail : les `app.py` tunisiens, leurs tests, `i18n-kit/`, `hf-space/`, `push.sh`,
`mutualisation-entre-pays.md`. Non vérifiés : variables d'IR salarié d'openfisca-morocco, compatibilité Python
(dépôts tunisiens `<3.13`), comptes shinyapps, position de l'hébergeur sur une exposition publique.
