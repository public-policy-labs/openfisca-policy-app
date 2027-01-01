# openfisca-policy-app

Generic engine for country policy-simulation apps built on [OpenFisca](https://openfisca.org) and
[openfisca-ceq](https://github.com/openfisca/openfisca-ceq): a country adapter declares its tax-benefit
system, its scenario, its aggregates and income concepts; the engine builds the baseline / reform pair,
computes aggregates and CEQ statistics (Gini, poverty headcount, deciles) and returns a result ready to
display or export.

This repository holds no data and no country-specific code. It is public.

## Status

Version 0.16.0 adds `python -m openfisca_policy_app.comparer`: snapshot of the typical-household amounts of a country
app, then comparison of two snapshots (before / after a model release), so that a model session measures the effect on
the app before publishing. See « Typical households before / after a release » below. « About » now shows the legislation
year, and hides the survey year when the country declares no data fingerprint (no microdata; 0.16.1: also an empty fingerprint when no data is declared to the deployment).

Version 0.17.0 writes one anonymous usage line per Shiny session when served by `python -m openfisca_policy_app.shiny`
(`[usage] session visitor=<code> automated=yes|no`): the visitor code is a keyed hash of the client address with a random
in-memory key renewed every UTC day, so no address is ever written. Behind a reverse proxy, list its address in
`POLICY_APP_TRUSTED_PROXIES` to hash the address it forwards (`X-Forwarded-For`). See `openfisca_policy_app/shiny/usage.py`.

Version 0.25.0 adds, on the « Data » page, a « Published and simulated revenue » table fed by `Country.targets`: for
each target of measure `sum`, the simulated amount (`Country.target_value` on the baseline), the published one, and the
pass-through coefficient published / simulated, with source and year (a year other than the simulated one is marked).
Shown only, never applied to any result; absent for a country without targets (`Country.revenue_targets`,
`Result.revenue_targets`).

Version 0.24.0 adds, in the typical households tab, a « Difference reform − baseline » box once a reform is
applied: the cascade and the side view (amounts) show reform minus law in force (`engine.typical_households.difference`:
steps matched by key, components too, so running sums and incomes are differences as well; the reform is then computed
on the whole grid). The table keeps both columns and their difference; the rates figure stays on the law in force.

Version 0.23.3 serves one HTML document (audit F-10): Shiny nested the page's `<html lang>` in a bare `<html>`; the
page is now built with `ui.page_html()`, its root carries `lang` and, in Arabic, `dir="rtl"` (no more script), the
header is the page's `h1` (same look) and the tabs' content is the `main` landmark when there is no sidebar.

Version 0.23.2 writes the thousands of the wage slider of « Typical households » with the separator of the language
(« 4 600 » in French, not « 4,600 »; audit F-15).

Version 0.23.1 hides the text of unexpected errors from visitors (Shiny's `sanitize_errors`, audit F-06): they see a
generic message, the server log keeps the error. `POLICY_APP_SANITIZE_ERRORS=0` shows it again, for development.

Version 0.23.0 applies the **AI use policy** of the core (`docs/conventions/politique-ia.md`, Q308). « About » ends
with its standard sentence (fr, en, es; ar first draft). The adapter lists the human reviews of its texts in
`reviewed.yml`, a list of `{path, lang, date, by, scope}` at the root of its Python package (package data; declare it so
that it is installed; `Country.reviewed_path()` may point elsewhere). A served language without an entry shows
« premier jet, en cours de relecture » / « first draft, under review » in the header and in « About ». Without any
`reviewed.yml` (absent or unreadable), the default language, the author's writing language, is spared and the other
served languages are flagged; once the file exists, every language needs an entry. A missing or invalid file never
breaks the app. The deployment calls `openfisca_policy_app.engine.reviewed.unreviewed_languages(country, languages,
strict=True)` to warn. See `openfisca_policy_app/engine/reviewed.py`.

Version 0.22.0 adds a **« Data » page** to the microdata app (LAB-14): the identity card of the dataset. It shows the
survey, the build chain (source files by name and short SHA-256, never by path; builder commit and code fingerprint;
sealed dataset and its files by step; checks), the sample and the population it represents (sums of weights), the
counts recorded by the builder and the income concepts with their poverty lines. Two optional hooks feed it:
`data_manifest(options)` (manifest of the sealed dataset, `dataset_releases` v1 or `fiche.json` of ceq-tunisie) and
`data_description(options, language)` (rows describing the survey). `Country.sample(scenario)` and `Result.sample` give
the sample figures (also exported). See `openfisca_policy_app/engine/data_sheet.py`.

Version 0.21.0 adds a **disclosure control** of the results drawn from microdata (LAB-12): a figure computed on fewer
than 10 households of the sample (decile row, poverty headcount, share of winners or losers in a decile) is withheld,
`—` on screen and `NaN` in the export, together with the shares that would let it be recomputed (winners, losers and
unchanged sum to 100 %). A count of zero is shown. The threshold is `Country.min_cell_size` (10 by default; `0` for
synthetic or public data); the deployment may raise it with `POLICY_APP_MIN_CELL_SIZE`. The export carries
`disclosure` (threshold, number of masked cells); the household counts never leave the engine. See
`openfisca_policy_app/engine/disclosure.py`.

Version 0.20.0 links the two instances of one address per country (LAB-29): the open instance (typical households, at
`/`) and the instance on microdata (behind a sign-in, at `/donnees/`). Set `POLICY_APP_MICRODATA_URL=/donnees/` on the
open one and `POLICY_APP_TYPICAL_URL=/` on the other: a link in the navigation bar and under « About » leads to the
other instance, the visitor's language kept (`?lang=`). Behind the proxy, Shiny accepts the WebSocket only if the proxy
sends the original host (`Host` and `X-Forwarded-Host`).

Version 0.18.0 adds the **individual simulator** (step 1 of `docs/plan-gabarit-simulateur.md`): any adapter of the
typical households contract is served alone, « Typical households » and « About » only, composition form open and custom
case selected, no survey:

```sh
POLICY_APP_COUNTRY=mali POLICY_APP_MICRODATA=0 python -m openfisca_policy_app.simulator --port 8000
```

(`create_simulator_app(country)` in Python; `docs/cas-types-contrat.md`, section « Mode simulateur ».)

Version 0.14.0 adds an optional `links(language)` member to `Country`: the country's pages outside the app (legal
guide, parameter explorer, sources) as `(label, url)` pairs, listed under « About ». None by default.

Version 0.13.0 makes the deployment contract explicit: `data_files()`, `data_directories(options)` (`DataDirectory`:
name, environment variable, workstation source, relative paths to include) and `data_problems(options)` become
optional members of `Country`, read by the deployment script (policy-lab-deploy `deployer.sh`), not by the engine.
They default to empty (no data to deploy, nothing to refuse), so existing adapters keep working; the deployment now
tests them for emptiness rather than for presence.

Version 0.12.0 adds two optional members to the contract for data debugging tools (tbs-explorer), not used by the
engine: `lineage(options)` (`ColumnLineage`: table, column, model variables fed, raw survey sources, preparation step,
check status; `lineage_from_socle` reads the socle-socio-fiscal `Lignage.json()` format) and `targets(options)`
(`Target`: an external figure — calibration margin, administrative count, national account — as a weighted `sum` or
`count` of a variable with equality filters), with `Country.target_value(scenario, target)` computing its simulated
counterpart. Both default to none, so existing adapters keep working.

Version 0.11.0 serves several languages from one instance, chosen by each visitor: `POLICY_APP_LANGUAGES=fr,ar`
(default language first) builds one page per language, picked by `?lang=xx` (else the default), with a language
switcher in the navigation bar; country, result cache and computing worker are shared. Arabic (`ar`, first draft to be
reviewed by an Arabic speaker) is written right to left (`dir="rtl"`; plots, typed numbers and code stay left to right,
`suite.css`), numbers as in French (`345 097,2`). Every declared language is checked complete against the French keys,
with the same placeholders. With one language the page is static, as before.

Version 0.10.0 lets the « Cas types » tab simulate a reform without any survey: when the country declares
`parameter_sections`, a « Réforme » block edits them (same fields, validation and `Reform` class as the reform tab,
shared through `shiny.scenario.parameter_editor` and `shiny.params.read_changes`), the case is computed under the law in
force and under the reform (`typical_cascades(..., reform=...)`), and the table shows law in force / reform /
difference (`engine.typical_households.compare`). It works with `POLICY_APP_GENERIC_TABS=0`; a country opts out with
`typical_reform = False`. The engine and interface texts are complete in Spanish (`es`; numbers written `1.234,5`),
checked against the French keys. It also carries the colours of node graphs below.

The common style sheet carries the colours of node graphs (`--tbs-graphe-…`, light and dark, read
by tbs-explorer's JavaScript), checked by `tests/test_suite_css.py`; `docs/ergonomie-applications.md` is the
convention of the suite's apps (charter, ergonomics rules, how validated changes move up here).

Version 0.9.1 lets a country place the « Cas types » tab among its panels (placeholder
`openfisca_policy_app.shiny.panels.TYPICAL_HOUSEHOLDS`; without it the tab comes first, before the country's panels):
with the generic tabs hidden, the country's dashboard stays the landing page (Tunisia).

Version 0.9.0 adds typical households: an engine (contract `Step`/`Field`/`WageAxis`/`TypicalHousehold`,
`check_cascade`, wage grid, rates bounded by disposable income) and a generic « Cas types » panel shown when the country
adapter follows the contract (expandable waterfall, side view, imputed steps hatched, labels translated by the
country catalogue). Contract and gaps: [`docs/cas-types-contrat.md`](docs/cas-types-contrat.md) (in French).

Version 0.8.2 shows the original value of a modified input struck through on the line of the input
(`suite.css`; the label stays for screen readers and in the tooltip), instead of a line under it.

Version 0.8.1 reads the numbers of `scenario.with_reference` in either convention (`5 000,5`, `5.000,5`,
`5,000.5`, `19 %`) when comparing an input to its original value.

Version 0.8.0 separates the parts of a simulation request in the interface (`openfisca_policy_app.shiny.scenario`):
titled blocks « Dataset » (survey, simulated year, ageing or nowcast convention, calibration), « Modelling
assumptions » (conventions that are not law) and « Legislation » (`scenario.block`), and the original value of an
edited parameter, shown under its input as soon as it differs (`scenario.with_reference`, compared in the browser by
`scenario.head()`). The generic interface uses them; a country's own pages can too. No change to the engine or the
contract.

Version 0.7.0 lets an installed distribution other than the adapter's (an app of the country) give its pages to
the generic interface: entry-point group `openfisca_policy_app.panels`, named like the country entry point, value
a callable `(language) -> list[Panel]`, read when the country is loaded by name. `generic_tabs=False`
(`POLICY_APP_GENERIC_TABS=0`) hides the generic baseline and reform tabs when the country's own pages replace
them: no computation, no background process, no sidebar; « About » stays. No change to the engine or the contract.

Version 0.6.0 computes in a background process (`openfisca_policy_app.engine.background.Worker`, taken from the
Tunisian app): one computation at a time for the whole server, warm process started in advance, cache shared by
the sessions, progress (waiting / computing, elapsed time) and a cancel button in the interface. On by default
when the country is loaded by name (`python -m openfisca_policy_app.shiny`; `POLICY_APP_BACKGROUND=0` to compute
in the server process, `POLICY_APP_TIMEOUT` in seconds, 900 by default); `create_app(country, worker=...)` otherwise.
The common style sheet keeps navbar links readable in dark mode. No change to the contract.

Version 0.5.0 adds the `extra_panels` hook (`openfisca_policy_app.shiny.panels.Panel`: navigation items of the
country, with their server function, inserted before « About »; passed to `create_app` or declared by an
`extra_panels(language)` method of the adapter) and the common style sheet of the Public Policy Lab suite
(`openfisca_policy_app.shiny.SUITE_CSS`, light and dark modes), used by the generic interface (brand header, dark
mode switch). No change to the engine or the contract.

Version 0.4.0 requires openfisca-ceq 3 (`>=3.0,<4`), which depends on OpenFisca-Policy instead of
OpenFisca-Survey-Manager (split into OpenFisca-Data-Manager and OpenFisca-Policy); no change to the engine or the
contract.

Version 0.3.0 adds a reproducible export (`Result.provenance`, `Result.reproduction_script()`, set
`Country.registry_name`), number formatting by language (`engine.formatting`), plotly charts (extra `shiny` now
needs `plotly` and `shinywidgets` instead of `matplotlib`) and extended statistics (`Country.extended_statistics`:
incidence by decile and instrument, Kakwani, Reynolds-Smolensky, winners and losers), all optional with defaults.

Version 0.2.0: `openfisca_policy_app.engine` and a first generic Shiny interface,
`openfisca_policy_app.shiny` (optional extra `shiny`). 0.2.0 adds three optional members to the contract
(`variants`, `parameter_sections`, `warnings`), all with defaults, so 0.1 adapters keep working. 0.1.1 added
`ScaleNotReducible`, a structured `ValueError` (fields and catalog key) raised by `prior_law_changes`.
Adapters: Tunisia (`ceq-tunisie`), Senegal and Mali (`openfisca-ceq-afrique-ouest`).

## Contract

A country subclasses `openfisca_policy_app.engine.Country`:

| Member | Role |
|---|---|
| `code`, `name`, `currency`, `survey_year` | identity (`name` is a catalog key) |
| `aggregates` | `Aggregate(variable, label, sign, group)`, in display order |
| `income_concepts` | `IncomeConcept(variable, label, poverty_line)` for the statistics |
| `weights`, `household_entity`, `people_variable` | weighting and per-capita statistics |
| `catalog` | labels by language (`Catalog`), merged over the engine catalog |
| `reference_system()` | reference tax-benefit system (abstract) |
| `build_scenario(options, reform)` | `Scenario` with `baseline`, plus `reform` when a reform class is given (abstract) |
| `cache_content`, `data_fingerprint`, `aggregate`, `household_values`, `statistics` | generic defaults, overridable |
| `variants` (0.2) | values of `Options.variant`, labels under `variant.<value>`; default `("reference",)` |
| `parameter_sections` (0.2) | `ParameterSection(label, parameters)`: parameters, scales or nodes offered for editing; default none |
| `warnings(options, language)` (0.2) | texts shown next to the results (conventions, model or data limits); default none |
| `rank_concept`, `welfare_concept`, `change_tolerance`, `extended_statistics(scenario)` (0.3) | incidence by decile and instrument, Kakwani, Reynolds-Smolensky, winners and losers (with the shares gaining or losing over 5 %, 0.19); defaults: first concept ranks, last concept measures gains, 1 currency unit; return `{}` to opt out |
| `data_files()`, `data_directories(options)`, `data_problems(options)` (0.13) | deployment only: survey files by `raw_data.ini` key, or sealed dataset directories (`DataDirectory`), and reasons to refuse deploying; default none |
| `min_cell_size` (0.21) | disclosure control: figures on fewer sample households are masked; default 10, `0` for synthetic or public data |
| `data_manifest(options)`, `data_description(options, language)`, `sample(scenario)` (0.22) | « Data » page: manifest of the sealed dataset, rows describing the survey, sample and population represented; defaults: none, none, from the household weight and number of people |
| `reviewed_path()` (0.23) | where `reviewed.yml` is (« reviewed » mark of the texts, AI use policy); default: root of the adapter's top-level package |
| `lineage(options)`, `targets(options)`, `target_value(scenario, target)` (0.12) | data debugging tools only: lineage of the input columns (`ColumnLineage`) and external figures to match (`Target`, weighted `sum` or `count`); default none |

Adapters are discovered through the entry-point group `openfisca_policy_app.countries`:

```toml
[project.entry-points."openfisca_policy_app.countries"]
tunisia = "ceq_tunisie.app:COUNTRY"
```

```python
from openfisca_policy_app.engine import load_country, simulate, validate

country = load_country("tunisia")
changes = {"taxes.vat.rate": 0.2}
assert not validate(changes, country.reference_system(), country.survey_year)
result = simulate(country, changes=changes)
result.aggregates_table(language="en")
```

## Reproducible export

`Result.to_json()` carries a `provenance` block (registry name, dataset fingerprint, versions of the engine,
of the adapter and of the legislation package used by the baseline simulation); it has no date, so the same
request gives the same file. `Result.reproduction_script()` returns a self-contained Python script that
loads the country by its registry name, rebuilds the options and changes, checks the dataset fingerprint and
the cache key, simulates, and compares every aggregate to the exported value (relative tolerance 1e-9); it
prints the versions that differ and exits with an error on any other difference. Limits: the script needs
the adapter and its data installed; versions are distribution versions (an editable install is not
identified by its commit); statistics (Gini, deciles) are not re-checked, only aggregates.

Labels are never hard-coded: every displayed text is a catalog key (`fr` is the reference language;
`Catalog.missing("en")` lists what is left to translate).

## Typical households before / after a release

```sh
POLICY_APP_COUNTRY=senegal python -m openfisca_policy_app.comparer snapshot /tmp/before.json
# install the candidate release of the model (or of the adapter) in the same environment, then:
POLICY_APP_COUNTRY=senegal python -m openfisca_policy_app.comparer snapshot /tmp/after.json
python -m openfisca_policy_app.comparer compare /tmp/before.json /tmp/after.json [--max 20] [--tolerance 0.01] [--markdown]
```

A snapshot holds every reading of the adapter for every predefined typical household, on a grid of wages around the
household's wage (0 and 0.5 to 30 times it), each step and component amount rounded to the cent, with the country, the
simulated year and the versions of the stack. The options are the adapter's defaults, so the environment of the app
(`POLICY_APP_YEAR`, `POLICY_APP_MICRODATA`…) applies. `compare` prints the changed versions, the number of differences
and the first ones (`--markdown`: a table for a pull request); it exits with 1 when an amount is missing on one side or
differs by more than the tolerance. French aliases: `calculer`, `comparer`. Without microdata the snapshot is light
(well under a minute); an adapter that reads a survey for its cascades loads it once.

## Generic interface

```sh
pip install "openfisca-policy-app[shiny]"
POLICY_APP_COUNTRY=senegal python -m openfisca_policy_app.shiny --port 8000
# or: POLICY_APP_COUNTRY=senegal shiny run openfisca_policy_app.shiny.app:app
```

Three tabs, built from the contract only: baseline (aggregates, Gini and poverty, mean income per capita by
decile), reform (editor of `parameter_sections` at the survey year, validation, baseline / reform / delta,
JSON export and reproduction script) and about (identity, data fingerprint, versions, warnings). A variant selector appears when the
country declares several variants. `POLICY_APP_LANGUAGE` picks the language (`fr` by default); `POLICY_APP_LANGUAGES=fr,ar` offers several, one per visitor (`?lang=ar`).
Displayed numbers follow the language (`openfisca_policy_app.engine.formatting`: thousands separator, decimal
mark, percentages in %, `—` when not computed); changed parameters are listed by label, before → after, in the
displayed unit. Exports keep raw numbers. A country adds tabs of its own with
`extra_panels` (see `openfisca_policy_app/shiny/panels.py`), from the adapter or from another distribution:

```toml
[project.entry-points."openfisca_policy_app.panels"]
tunisia = "app.panels:extra_panels"   # (language) -> list[Panel]
```

`POLICY_APP_GENERIC_TABS=0` then keeps only these panels and « About »; other apps of the suite read the style sheet
`openfisca_policy_app.shiny.SUITE_CSS` (`ui.include_css(SUITE_CSS)`). Decile charts are plotly figures (`shinywidgets`; the plotly bundle is served once by the app
instead of being sent with every figure).

Limits: the editable values are read on `reference_system()` at the survey
year whatever the variant; rates are shown in percent only when their unit is a rate unit (scale rates
without a unit are assumed to be rates); no projection; typical households only for adapters that implement
the contract of `docs/cas-types-contrat.md`.

What is missing compared with PolicyEngine, and in which order to catch up (in French):
[`docs/a-rattraper-policyengine.md`](docs/a-rattraper-policyengine.md).

## Development

```sh
uv sync --group dev
uv run pytest
```

The tests use a fake country defined in `tests/fake_country.py` (tiny tax-benefit system, 40 synthetic
households, nothing read from disk); it is also a template for a new adapter.

## License

AGPL-3.0-or-later.
