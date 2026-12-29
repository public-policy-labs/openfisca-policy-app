"""Generic Shiny interface of a country adapter: baseline, parametric reform, about.

It reads only the :class:`~openfisca_policy_app.engine.Country` contract: identity, aggregates, income
concepts, variants, parameter sections, warnings and catalog. Nothing in it names a country.

Run: ``POLICY_APP_COUNTRY=<entry point> shiny run openfisca_policy_app.shiny.app:app`` or
``python -m openfisca_policy_app.shiny`` (environment: ``POLICY_APP_COUNTRY``, ``POLICY_APP_LANGUAGE``).

Computations (0.6): in a background process (:mod:`openfisca_policy_app.engine.background`: one at a time for
the whole server, warm process started in advance, cancellable) when the country is loaded by name, which is
the case of ``python -m openfisca_policy_app.shiny`` (``POLICY_APP_BACKGROUND=0`` computes in the server
process); in the server process when a country object is given, unless a ``Worker`` is passed. Either way the
outputs wait for their result without blocking the other outputs of the session.

Generic tabs (0.7): ``generic_tabs=False`` (``POLICY_APP_GENERIC_TABS=0``) keeps only the country's panels and
« About », for a country whose own pages replace baseline and reform: no computation, no worker, no sidebar.

Survey choice (0.15): a country declaring several ``survey_years`` gets a « Survey » select in the dataset block; it
sets ``Options.year`` (survey and simulated legislation of the same year). The parameter editor, the texts naming
the year and « About » then follow the chosen year; changing it clears a submitted reform. The typical households
tab stays on the default year.

Simulator mode (0.18, ``simulator=True``, :mod:`openfisca_policy_app.simulator`): the typical households tab alone, with
« About » (no generic tab, no country panel, no survey row), composition form open and custom case selected; for a
public individual simulator (``docs/cas-types-contrat.md``, section « Mode simulateur »).

Limit: the editable values are read on ``country.reference_system()`` at the simulated year, whatever the variant.
"""

from __future__ import annotations

import dataclasses
import functools
import os
import urllib.parse

from shiny import App, reactive, render, ui

from openfisca_policy_app.engine import (
    Country,
    ResultCache,
    cache_key,
    data_sheet,
    disclosure,
    load_country,
    simulate,
    typical_households,
    versions,
)
from openfisca_policy_app.engine.background import Cancelled, ComputationFailed, Timeout, Worker
from openfisca_policy_app.engine.formatting import format_number
from openfisca_policy_app.engine.provenance import script_filename
from openfisca_policy_app.engine.reviewed import unreviewed_languages
from openfisca_policy_app.shiny import SUITE_CSS, display, figures, params, scenario
from openfisca_policy_app.shiny import data_page as data_page_ui
from openfisca_policy_app.shiny.panels import Panel, checked, country_panels, installed_panels, placed
from openfisca_policy_app.shiny.texts import interface_texts
from openfisca_policy_app.shiny.typical_households import panel as typical_panel

COUNTRY_VARIABLE, LANGUAGE_VARIABLE = "POLICY_APP_COUNTRY", "POLICY_APP_LANGUAGE"
#: ``0`` computes in the server process even when the country is loaded by name.
BACKGROUND_VARIABLE, TIMEOUT_VARIABLE = "POLICY_APP_BACKGROUND", "POLICY_APP_TIMEOUT"
#: ``0`` hides the generic baseline and reform tabs (the country's panels replace them).
GENERIC_TABS_VARIABLE = "POLICY_APP_GENERIC_TABS"
#: ``0`` shows the text of unexpected errors to the visitor (development). By default (0.23.1, audit F-06, OWASP A05)
#: the app sanitizes them: the visitor sees Shiny's generic message, the full error stays in the server log.
SANITIZE_ERRORS_VARIABLE = "POLICY_APP_SANITIZE_ERRORS"
#: One address per country (0.20, LAB-29): the open instance (typical households, at ``/``) and the instance on
#: microdata (behind a sign-in, at ``/donnees/``) link to each other. On the open instance, the address of the instance
#: on microdata; on that one, the address of the open instance. Unset: no link.
MICRODATA_URL_VARIABLE, TYPICAL_URL_VARIABLE = "POLICY_APP_MICRODATA_URL", "POLICY_APP_TYPICAL_URL"
#: Languages offered to the visitor (comma-separated, default first) and the query parameter that picks one.
LANGUAGES_VARIABLE, LANGUAGE_PARAMETER = "POLICY_APP_LANGUAGES", "lang"
#: Name of each language in itself, for the language switcher.
LANGUAGE_NAMES = {"fr": "Français", "en": "English", "es": "Español", "ar": "العربية"}
RTL_LANGUAGES = ("ar",)


_input_value = scenario.input_value      # kept for compatibility (0.10: moved to ``scenario``)


def create_app(country: Country | None = None, language: str | None = None,
               extra_panels: list[Panel] | None = None, worker: Worker | None = None,
               generic_tabs: bool | None = None, languages: list[str] | tuple[str, ...] | None = None,
               simulator: bool = False) -> App:
    """Shiny app of ``country`` (default: the entry point named by ``POLICY_APP_COUNTRY``).

    ``languages`` (0.11): languages offered to the visitor, the first one by default (default:
    ``POLICY_APP_LANGUAGES``, comma-separated, else ``[language]``); ``language`` is put first when given. With
    several languages, one instance serves them all: each page is built in the language of ``?lang=`` (else the
    default), with a language switcher in the navigation bar; country, cache and worker are shared. Arabic is
    written right to left.
    ``extra_panels``: navigation items of the country, inserted before « About
    (:mod:`openfisca_policy_app.shiny.panels`); default: the adapter's ``extra_panels(language)`` if any, then,
    when the country is loaded by name, the panels installed under that name (group
    ``openfisca_policy_app.panels``).
    ``worker``: background computation; default: one when the country is loaded by name (module docstring).
    ``generic_tabs``: show the baseline and reform tabs (default: ``POLICY_APP_GENERIC_TABS``, else yes);
    hiding them requires at least one panel.
    ``simulator`` (0.18): the typical households tab and « About » only (module docstring); the country must
    implement the typical households contract (``ValueError`` otherwise).
    """
    languages = offered_languages(language, languages)
    language = languages[0]
    if simulator:
        generic_tabs, extra_panels = False, []
    if generic_tabs is None:
        generic_tabs = os.environ.get(GENERIC_TABS_VARIABLE, "1") != "0"
    name = None
    if country is None:
        name = os.environ[COUNTRY_VARIABLE]
        country = load_country(name, language=language)
        if worker is None and generic_tabs and os.environ.get(BACKGROUND_VARIABLE, "1") != "0":
            worker = Worker(functools.partial(load_country, name, language=language),
                            timeout=float(os.environ.get(TIMEOUT_VARIABLE, "900")))
    if simulator and not typical_households.supported(country):
        raise ValueError(f"simulator mode needs the typical households contract ({type(country).__name__})")
    if not generic_tabs:
        worker = None                       # nothing to compute
    cache = ResultCache(size=8)
    built = {}
    for lang in languages:
        panels = extra_panels if extra_panels is not None else (
            country_panels(country, lang) + (installed_panels(name, lang) if name else []))
        built[lang] = _build(country, lang, languages, checked(panels), worker, generic_tabs, cache, simulator)
    if worker is not None:
        worker.prepare()                    # the first computing process warms up while the app starts
    static_assets = figures.static_assets()
    if len(languages) == 1:
        return _sanitized(App(*built[language], static_assets=static_assets))

    def page(request):
        return built[chosen_language(request.query_params.get(LANGUAGE_PARAMETER), languages)][0]

    def server(input, output, session):
        with reactive.isolate():
            search = session.clientdata.url_search()
        values = urllib.parse.parse_qs((search or "").lstrip("?")).get(LANGUAGE_PARAMETER, [None])
        built[chosen_language(values[0], languages)][1](input, output, session)

    return _sanitized(App(page, server, static_assets=static_assets))


def _sanitized(app: App) -> App:
    """``app`` with unexpected errors hidden from the visitor (``App.sanitize_errors``, off by default in Shiny),
    unless ``POLICY_APP_SANITIZE_ERRORS=0``. :class:`shiny.types.SafeException` messages are still shown."""
    app.sanitize_errors = os.environ.get(SANITIZE_ERRORS_VARIABLE, "1") != "0"
    return app


def offered_languages(language: str | None = None, languages=None) -> list[str]:
    """Languages offered, default first (arguments, then ``POLICY_APP_LANGUAGES``, ``POLICY_APP_LANGUAGE``, fr).

    >>> offered_languages("ar", ["fr", "ar"]), offered_languages(None, ("fr", "ar")), offered_languages("en")
    (['ar', 'fr'], ['fr', 'ar'], ['en'])
    """
    if languages is None:
        languages = [x.strip() for x in os.environ.get(LANGUAGES_VARIABLE, "").split(",") if x.strip()]
    languages = list(dict.fromkeys(languages))
    language = language or (languages[0] if languages else None) or os.environ.get(LANGUAGE_VARIABLE) or "fr"
    return [language] + [x for x in languages if x != language]


def chosen_language(requested: str | None, languages) -> str:
    """``requested`` if offered, else the default (first) language.

    >>> chosen_language("ar", ["fr", "ar"]), chosen_language("xx", ["fr", "ar"]), chosen_language(None, ["fr"])
    ('ar', 'fr', 'fr')
    """
    return requested if requested in languages else languages[0]


def language_switcher(language: str, languages) -> ui.Tag | None:
    """Links ``?lang=xx`` to the other offered languages, each named in its own language (none if only one)."""
    if len(languages) < 2:
        return None
    return ui.div(*[ui.a(LANGUAGE_NAMES.get(x, x), href=f"?{LANGUAGE_PARAMETER}={x}", lang=x, hreflang=x,
                         class_="suite-langue" + (" active" if x == language else ""),
                         **({"aria-current": "true"} if x == language else {}))
                    for x in languages], class_="suite-langues")


def instance_links(language: str, t) -> list[tuple[str, str]]:
    """(label, address) of the other instance of the country (:data:`MICRODATA_URL_VARIABLE`,
    :data:`TYPICAL_URL_VARIABLE`), the visitor's language kept by ``?lang=``."""
    out = []
    for variable, key in ((MICRODATA_URL_VARIABLE, "link.microdata"), (TYPICAL_URL_VARIABLE, "link.typical")):
        url = os.environ.get(variable, "").strip()
        if url:
            out.append((t(key), f"{url}{'&' if '?' in url else '?'}{LANGUAGE_PARAMETER}={language}"))
    return out


def instance_switch(links) -> ui.Tag | None:
    """Links of the navigation bar to the other instance (none without one)."""
    if not links:
        return None
    return ui.div(*[ui.a(label, href=url, class_="suite-instance") for label, url in links], class_="suite-instances")


# Empty icon: without it the browser asks for /favicon.ico, which the app does not serve (404 in the console).
NO_FAVICON = ui.tags.link(rel="icon", href="data:,")


DEPENDENCIES_MARK = '<meta name="policy-app-dependencies" content="">'


def html_document(page: ui.Tag, language: str):
    """``page`` (a ``ui.page_*()`` result: a whole ``<html>``) as the one document served (audit F-10).

    Given a tag tree, Shiny wraps it in a document of its own, so the page's ``<html lang>`` ended up nested in a
    bare ``<html>`` (Shiny 1.10 and 1.11). ``ui.page_html()`` serves a document as is, with Shiny's dependencies
    and the page's inserted at the mark. The root carries ``lang`` and, for an RTL language, ``dir="rtl"``
    (adjustments in ``suite.css``, under ``[dir=rtl]``); the tabs' content is the ``main`` landmark when the
    layout has none (no sidebar).
    """
    page = page.tagify()
    if language in RTL_LANGUAGES:
        page.attrs["dir"] = "rtl"
    html = page.get_html_string().replace("<head>", '<head>\n<meta charset="utf-8"/>\n' + DEPENDENCIES_MARK, 1)
    if "<main" not in html:
        html = html.replace('class="tab-content"', 'class="tab-content" role="main"', 1)
    # page_html() puts Shiny's own dependencies first (jQuery, Shiny...): not a second time.
    shiny_own = {dependency.name for dependency in ui.page_html(DEPENDENCIES_MARK)._deps}
    return ui.page_html("<!DOCTYPE html>\n" + html, deps_replace_pattern=DEPENDENCIES_MARK,
                        extra_deps=[x for x in _dependencies(page) if x.name not in shiny_own])


def _dependencies(tags) -> list:
    """HTML dependencies of ``tags``, with those nested in a dependency's head (``ui.include_css()`` inside
    ``ui.head_content()``), each first in the order of the page."""
    found = {}
    for dependency in tags.get_dependencies():
        if dependency.head is not None:
            for nested in _dependencies(dependency.head):
                found.setdefault(nested.name, nested)
        found.setdefault(dependency.name, dependency)
    return list(found.values())


def _build(country: Country, language: str, languages, panels: list[Panel], worker: Worker | None,
           generic_tabs: bool, cache: ResultCache, simulator: bool = False):
    """Page and server of ``country`` in ``language``."""
    texts = interface_texts(country)

    def t(key, /, **values):
        return texts.text(key, language, **values)

    # Contract of the typical households: tab before the country's panels, or at the place of TYPICAL_HOUSEHOLDS.
    typical = (typical_panel(country, language, t, texts, simulator=simulator)
               if typical_households.supported(country) else None)
    panels = placed(panels, typical)
    if not generic_tabs and not panels:
        raise ValueError("generic_tabs=False needs at least one extra panel")
    country_name = t(country.name)
    siblings = instance_links(language, t)
    notice = draft_notice(country, language, languages, t)
    system = country.reference_system()
    defaults = country.default_options()
    year = country.year(defaults)
    survey_years = tuple(int(y) for y in country.survey_years)
    choose_survey = generic_tabs and len(survey_years) > 1

    @functools.cache
    def fields_for(y):
        return params.fields(country, system, y, language, texts)

    fields = fields_for(year)
    unit = t("unit.per_capita", currency=country.currency)

    variants = {v: t(f"variant.{v}") for v in country.variants}
    concepts = {c.variable: t(c.label) for c in country.income_concepts}
    ordered = list(concepts)
    rank_label = concepts.get(country.rank_concept or (ordered[0] if ordered else ""), country.rank_concept)
    welfare_label = concepts.get(country.welfare_concept or (ordered[-1] if ordered else ""), country.welfare_concept)

    editor = scenario.parameter_editor(fields, country.parameter_sections, t, language)

    generic = [ui.nav_panel(
            t("tab.baseline"),
            ui.output_ui("warnings_baseline"),
            ui.output_ui("baseline_status"),
            ui.output_ui("baseline_intro") if choose_survey else
            ui.p(t("text.baseline_intro", year=year, survey_year=country.survey_year, currency=country.currency)),
            ui.layout_columns(
                ui.card(ui.card_header(t("heading.aggregates")), ui.output_data_frame("baseline_aggregates")),
                ui.card(ui.card_header(t("heading.inequality")), ui.output_data_frame("baseline_inequality")),
                col_widths=(6, 6)),
            ui.card(ui.card_header(t("heading.deciles", unit=unit)), figures.output_figure("baseline_deciles")),
            ui.card(ui.card_header(t("heading.incidence", concept=rank_label)),
                    ui.output_data_frame("baseline_incidence"),
                    ui.p(t("text.incidence"), class_="text-muted small")),
        ),
        ui.nav_panel(
            t("tab.reform"),
            ui.layout_sidebar(
                ui.sidebar(
                    ui.input_action_button("simulate", t("button.simulate"), class_="btn-primary"),
                    ui.input_action_button("reset", t("button.reset")),
                    ui.input_action_button("cancel", t("button.cancel"), class_="btn-outline-secondary btn-sm"),
                    scenario.block(scenario.LEGISLATION, t("block.legislation"), ui.output_ui("legislation_editor"))
                    if choose_survey else
                    scenario.block(scenario.LEGISLATION, t("block.legislation"), editor,
                                   note=t("text.legislation_note", year=year)),
                    width=420),
                ui.output_ui("warnings_reform"),
                ui.output_ui("reform_status"),
                ui.card(ui.card_header(t("heading.aggregates")), ui.output_data_frame("reform_aggregates")),
                ui.card(ui.card_header(t("heading.inequality")), ui.output_data_frame("reform_inequality")),
                ui.card(ui.card_header(t("heading.deciles_delta", unit=unit)), figures.output_figure("reform_deciles")),
                ui.card(ui.card_header(t("heading.winners", concept=rank_label)),
                        ui.output_data_frame("reform_winners"),
                        ui.p(t("text.winners", concept=welfare_label, currency=country.currency,
                               tolerance=format_number(country.change_tolerance, language, 1)),
                             class_="text-muted small"),
                        ui.p(t("text.disclosure", n=disclosure.min_cell_size(country)), class_="text-muted small")
                        if disclosure.min_cell_size(country) > 0 else None),
                ui.card(ui.card_header(t("heading.progressivity")), ui.output_data_frame("reform_progressivity"),
                        ui.p(t("text.progressivity", concept=rank_label), class_="text-muted small")),
                ui.div(ui.download_button("download", t("button.download")),
                       ui.download_button("download_script", t("button.download_script")),
                       class_="d-flex gap-2"),
                ui.p(t("text.download_script"), class_="text-muted small"),
            ),
        ),
        ui.nav_panel(t("tab.data"), ui.output_ui("data_page"))] if generic_tabs else []
    sidebar = ui.sidebar(
        scenario.block(scenario.DATASET, t("block.dataset"),
                       ui.output_ui("dataset_note"),
                       ui.input_select("survey_year", t("input.survey"),
                                       {str(y): country.survey_label(y, language) for y in survey_years},
                                       selected=str(year)),
                       ui.input_select("variant", t("input.variant"), variants, selected=defaults.variant))
        if choose_survey else
        scenario.block(scenario.DATASET, t("block.dataset"),
                       ui.input_select("variant", t("input.variant"), variants, selected=defaults.variant),
                       note=t("text.dataset_note", year=year, survey_year=country.survey_year)),
        ui.input_select("concept", t("input.concept"), concepts),
        open="always" if len(variants) > 1 or choose_survey else "desktop", width=320) if generic_tabs else None
    app_ui = html_document(ui.page_navbar(
        *generic,
        *[panel.nav for panel in panels],
        ui.nav_panel(t("tab.about"), ui.output_ui("about")),
        ui.nav_spacer(),
        ui.nav_control(ui.div(instance_switch(siblings), language_switcher(language, languages),
                              ui.input_dark_mode(id="mode"),
                              class_="suite-reglages")),
        sidebar=sidebar,
        # Header of the suite (brand + context), as in tbs-explorer; style sheet of the suite (SUITE_CSS).
        # The page's one h1 (F-10), styled as before.
        title=ui.div(ui.h1(ui.span("Public Policy Lab", class_="marque"), ui.span(country_name, class_="contexte"),
                           class_="entete-titre"),
                     notice, class_="entete"),
        window_title=t("app.title", country=country_name),
        header=ui.head_content(ui.include_css(SUITE_CSS), scenario.head(), NO_FAVICON),
        id="tabs",
        lang=language,
    ), language)

    def server(input, output, session):
        for panel in panels:
            if panel.server is not None:
                panel.server(input, output, session)
        submitted = reactive.value({})
        errors = reactive.value([])

        def options():
            if not generic_tabs:
                return defaults
            if choose_survey:
                return dataclasses.replace(defaults, variant=input.variant(), year=int(input.survey_year()))
            return dataclasses.replace(defaults, variant=input.variant())

        def current_year():
            return country.year(options())

        if choose_survey:
            @reactive.effect
            @reactive.event(input.survey_year, ignore_init=True)
            def _survey_changed():
                # The editor is rebuilt with the law of the new year: a submitted reform no longer matches it.
                errors.set([])
                submitted.set({})

            @render.ui
            def legislation_editor():
                y = current_year()
                return ui.div(ui.p(t("text.legislation_note", year=y), class_="bloc-note"),
                              scenario.parameter_editor(fields_for(y), country.parameter_sections, t, language))

            @render.ui
            def dataset_note():
                opts = options()
                return ui.p(t("text.dataset_note", year=country.year(opts), survey_year=country.dataset_year(opts)),
                            class_="bloc-note")

            @render.ui
            def baseline_intro():
                opts = options()
                return ui.p(t("text.baseline_intro", year=country.year(opts), survey_year=country.dataset_year(opts),
                              currency=country.currency))

        def token(kind):
            return f"{session.id}:{kind}"

        async def compute(kind, opts, changes):
            key = cache_key(country.cache_content(opts, changes))
            result = cache.get(key)
            if result is None:
                if worker is None:
                    result = simulate(country, opts, changes)
                else:
                    result, _ = await worker.simulate(token(kind), key, country, opts, changes)
                cache[key] = result
            return result

        @reactive.extended_task
        async def baseline_task(opts):
            return await compute("baseline", opts, {})

        @reactive.extended_task
        async def reform_task(opts, changes):
            return await compute("reform", opts, changes)

        if generic_tabs:
            @reactive.effect
            def _launch_baseline():
                opts = options()
                with reactive.isolate():
                    baseline_task.cancel()
                    baseline_task.invoke(opts)

            @reactive.effect
            def _launch_reform():
                opts, changes = options(), submitted()
                with reactive.isolate():
                    reform_task.cancel()
                    reform_task.invoke(opts, changes)

        @reactive.effect
        @reactive.event(input.cancel)
        def _cancel():
            reform_task.cancel()

        @reactive.calc
        def baseline():
            return baseline_task.result()

        @reactive.calc
        def reform():
            return reform_task.result()

        def status_ui(task, kind):
            """Progress (waiting in the queue or computing, elapsed time) or failure of a computation."""
            status = task.status()
            if status == "running":
                reactive.invalidate_later(1)
                state = worker.state(token(kind)) if worker is not None else None
                if state is None:
                    text = t("text.computing")
                else:
                    seconds = format_number(state["elapsed"], language, 0)
                    text = (t("text.waiting", ahead=state["ahead"], seconds=seconds) if state["phase"] == "waiting"
                            else t("text.computing_since", seconds=seconds))
                return ui.div(ui.span(class_="spinner-border spinner-border-sm me-2", role="status"), text,
                              class_="alert alert-info")
            if status == "cancelled":
                return ui.div(t("text.cancelled"), class_="alert alert-secondary")
            if status == "error":
                try:
                    task.result()
                except Cancelled:
                    return ui.div(t("text.cancelled"), class_="alert alert-secondary")
                except ComputationFailed as exc:
                    return ui.div(t("text.failed", message=exc.message), class_="alert alert-danger")
                except (Timeout, Exception) as exc:  # noqa: BLE001 -- shown to the user
                    return ui.div(t("text.failed", message=str(exc)), class_="alert alert-danger")
            return None

        @render.ui
        def baseline_status():
            return status_ui(baseline_task, "baseline")

        @reactive.effect
        @reactive.event(input.simulate)
        def _simulate():
            y = current_year()
            shown = fields_for(y)
            changes, messages = params.read_changes(shown, {f.id: input[f.id]() for f in shown}, system, y,
                                                    language, texts)
            errors.set(messages)
            if not messages:
                submitted.set(changes)

        @reactive.effect
        @reactive.event(input.reset)
        def _reset():
            scenario.reset_parameters(fields_for(current_year()))
            errors.set([])
            submitted.set({})

        def warnings_ui():
            items = country.warnings(options(), language)
            if not items:
                return None
            return ui.div(ui.strong(t("text.warnings")), ui.tags.ul(*[ui.tags.li(w) for w in items]),
                          class_="alert alert-warning")

        @render.ui
        def warnings_baseline():
            return warnings_ui()

        @render.ui
        def warnings_reform():
            return warnings_ui()

        @render.data_frame
        def baseline_aggregates():
            return display.aggregates(baseline(), language, reform=False)

        @render.data_frame
        def baseline_inequality():
            return display.inequality(baseline(), language, reform=False)

        def deciles_plot(result, delta: bool):
            table = result.deciles_table(input.concept(), language)
            return figures.widget(figures.deciles(table, delta, language, x_title=t("column.decile")))

        @render.data_frame
        def baseline_incidence():
            return display.incidence(baseline(), "baseline", language)

        @render.data_frame
        def reform_winners():
            return display.winners(reform(), language)

        @render.data_frame
        def reform_progressivity():
            return display.progressivity(reform(), language)

        @figures.render_figure
        def baseline_deciles():
            return deciles_plot(baseline(), delta=False)

        @render.ui
        def reform_status():
            parts = []
            if errors():
                parts.append(ui.div(ui.strong(t("text.errors")), ui.tags.ul(*[ui.tags.li(e) for e in errors()]),
                                    class_="alert alert-danger"))
            progress = status_ui(reform_task, "reform")
            if progress is not None or reform_task.status() != "success":
                return ui.div(*parts, progress)
            result = reform()
            if result.unchanged:
                parts.append(ui.p(t("text.no_change")))
            else:
                parts.append(ui.div(ui.strong(t("text.changes")),
                                    ui.tags.ul(*[ui.tags.li(line) for line in
                                                  display.change_lines(result.changes, fields_for(current_year()),
                                                                       language)])))
            parts.append(ui.p(t("text.duration", households=format_number(result.n_households, language),
                                seconds=format_number(result.duration, language, 1)), class_="text-muted small"))
            return ui.div(*parts)

        @render.data_frame
        def reform_aggregates():
            return display.aggregates(reform(), language)

        @render.data_frame
        def reform_inequality():
            return display.inequality(reform(), language)

        @figures.render_figure
        def reform_deciles():
            return deciles_plot(reform(), delta=True)

        @render.download_button(filename=lambda: f"policy-app-{country.code}-{reform().cache_key[:12]}.json")
        def download():
            yield reform().to_json()

        @render.download_button(filename=lambda: script_filename(reform()))
        def download_script():
            yield reform().reproduction_script()

        @render.ui
        def data_page():
            result = baseline() if baseline_task.status() == "success" else None
            sheet = data_sheet(country, options(), result, language)
            return data_page_ui.page(sheet, t, lambda key: country.label(key, language), country.currency, language)

        @render.ui
        def about():
            variant = options().variant
            data = ([(t("about.legislation_year"), str(country.year(options())))] if simulator
                    else dataset_rows(country, options(), t))
            rows = [(t("about.country"), country_name), (t("about.currency"), country.currency), *data,
                    (t("input.variant"), variants.get(variant, variant))]
            stack = (baseline().provenance.get("versions") if generic_tabs else None) or versions(country, system)
            rows.append((t("about.versions"), ", ".join(f"{k} {v}" for k, v in stack.items())))
            if generic_tabs:
                rows.append((t("about.cache_key"), reform().cache_key))
            items = country.warnings(options(), language)
            return ui.div(
                ui.tags.table(*[ui.tags.tr(ui.tags.th(k), ui.tags.td(v)) for k, v in rows], class_="table"),
                about_links(country, language, t, siblings),
                ui.h5(t("text.warnings")),
                ui.tags.ul(*[ui.tags.li(w) for w in items]) if items else ui.p(t("text.no_warnings")),
                about_ai(t, notice is not None))

    return app_ui, server


def dataset_rows(country, options, t) -> list[tuple[str, str]]:
    """« About » rows on the simulated data: legislation year, then survey year and data fingerprint. The survey year is
    not shown without microdata (0.16): fingerprint ``None`` (convention of typical-households-only instances), or
    empty with no data declared to the deployment (``data_files`` and ``data_directories`` empty, 0.16.1)."""
    fingerprint = country.data_fingerprint(options)
    rows = [(t("about.legislation_year"), str(country.year(options)))]
    if has_microdata(country, options, fingerprint):
        rows.append((t("about.survey_year"), str(country.dataset_year(options))))
    return [*rows, (t("about.dataset"), fingerprint or t("about.none"))]


def has_microdata(country, options, fingerprint) -> bool:
    if fingerprint is None:
        return False
    if fingerprint:
        return True
    try:
        return bool(country.data_files() or country.data_directories(options))
    except Exception:  # noqa: BLE001 — a broken deployment declaration must not break « About »
        return True


def draft_notice(country, language, languages, t) -> ui.Tag | None:
    """Discreet mention « first draft, under review » in the header when ``language`` is served without a human review
    in the adapter's ``reviewed.yml`` (AI use policy, :mod:`openfisca_policy_app.engine.reviewed`), else nothing."""
    if language not in unreviewed_languages(country, languages):
        return None
    return ui.span(t("about.draft"), class_="suite-brouillon")


def about_ai(t, draft: bool = False) -> ui.Tag:
    """Standard sentence of the AI use policy (core ``politique-ia.md``), and the first-draft mention if any."""
    return ui.div(ui.p(t("about.ai_policy"), class_="text-muted small"),
                  ui.p(ui.strong(t("about.draft")), class_="small") if draft else None,
                  class_="suite-politique-ia")


def about_links(country, language, t, siblings=()):
    """List of the other instance of the country (same tab) and of the country's outside pages
    (:meth:`Country.links`, new tab), or nothing when there is none."""
    links = country.links(language)
    if not links and not siblings:
        return None
    return ui.div(ui.h5(t("about.links")), ui.tags.ul(
        *[ui.tags.li(ui.tags.a(label, href=url)) for label, url in siblings],
        *[ui.tags.li(ui.tags.a(label, href=url, target="_blank", rel="noopener")) for label, url in links]))


def __getattr__(name):
    # ``shiny run openfisca_policy_app.shiny.app:app`` builds the app on first access only.
    if name == "app":
        return create_app()
    raise AttributeError(name)
