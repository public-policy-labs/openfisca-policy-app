"""Generic interface: editable fields (no Shiny needed) and app construction on the fake country."""

import pytest

from openfisca_policy_app.engine import Options, validate
from openfisca_policy_app.shiny import params
from openfisca_policy_app.shiny.texts import SHINY_CATALOG, interface_texts


def test_contract_optional_hooks_have_defaults(country):
    assert country.variants == ("reference",)
    assert country.warnings(Options()) == []


def test_fields_read_at_the_survey_year(country):
    fields = params.fields(country, country.reference_system(), 2024, "fr", interface_texts(country))
    by_path = {f.path: f for f in fields}
    assert list(by_path) == [
        "taxes.income_tax.brackets[0].threshold", "taxes.income_tax.brackets[0].rate",
        "taxes.income_tax.brackets[1].threshold", "taxes.income_tax.brackets[1].rate",
        "taxes.income_tax.brackets[2].threshold", "taxes.income_tax.brackets[2].rate",
        "taxes.vat.rate", "benefits.basic_income", "benefits.income_ceiling"]
    assert by_path["taxes.income_tax.brackets[1].threshold"].value == 6000
    assert by_path["taxes.income_tax.brackets[2].rate"].displayed == pytest.approx(35)
    assert by_path["taxes.vat.rate"].percent and by_path["taxes.vat.rate"].label.endswith("(%)")
    assert not by_path["benefits.basic_income"].percent and by_path["benefits.basic_income"].value == 700
    assert by_path["taxes.income_tax.brackets[1].rate"].label == "income tax — tranche 2 : taux (%)"
    assert len({f.id for f in fields}) == len(fields)


def test_changes_only_what_differs_and_validates(country):
    system = country.reference_system()
    fields = params.fields(country, system, 2024)
    shown = {f.id: f.displayed for f in fields}
    assert params.changes(fields, shown) == {}
    vat = next(f for f in fields if f.path == "taxes.vat.rate")
    shown[vat.id] = 20
    shown[next(f for f in fields if f.path == "benefits.basic_income").id] = None
    changes = params.changes(fields, shown)
    assert changes == {"taxes.vat.rate": pytest.approx(0.20)}
    assert validate(changes, system, 2024) == []


def test_interface_catalog_complete_in_english():
    assert SHINY_CATALOG.missing("en") == []


def test_app_builds_without_naming_a_country(country):
    pytest.importorskip("shiny")
    from openfisca_policy_app.shiny.app import create_app

    app = create_app(country, "fr")
    html = str(app.ui["html"]) if isinstance(app.ui, dict) else str(app.ui)
    assert "Public Policy Lab — Pays factice" in html
    assert params.field_id("taxes.vat.rate") in html


def test_errors_are_sanitized_unless_asked(country, monkeypatch):
    pytest.importorskip("shiny")
    from openfisca_policy_app.shiny.app import SANITIZE_ERRORS_VARIABLE, create_app

    monkeypatch.delenv(SANITIZE_ERRORS_VARIABLE, raising=False)
    assert create_app(country, "fr").sanitize_errors is True
    assert create_app(country, "fr", languages=["fr", "en"]).sanitize_errors is True
    monkeypatch.setenv(SANITIZE_ERRORS_VARIABLE, "0")
    assert create_app(country, "fr").sanitize_errors is False


def test_every_interface_key_is_in_the_catalogs():
    import pathlib
    import re

    from openfisca_policy_app.engine import ENGINE_CATALOG

    source = (pathlib.Path(__file__).parents[1] / "openfisca_policy_app" / "shiny" / "app.py").read_text()
    keys = set(re.findall(r'\bt\("([a-z_]+\.[a-z_]+)"', source))
    assert keys, "no key found"
    known = SHINY_CATALOG.keys() | ENGINE_CATALOG.keys()
    assert sorted(keys - known) == []


def test_extra_panels_inserted_before_about_and_served(country):
    pytest.importorskip("shiny")
    from shiny import render, ui

    from openfisca_policy_app.shiny import SUITE_CSS
    from openfisca_policy_app.shiny.app import create_app
    from openfisca_policy_app.shiny.panels import Panel

    called = []

    def server(input, output, session):
        called.append(session)

        @render.text
        def country_note():
            return "note"

    panel = Panel(nav=ui.nav_panel("Validation du pays", ui.output_text("country_note")), server=server)
    app = create_app(country, "fr", extra_panels=[panel])
    html = str(app.ui["html"]) if isinstance(app.ui, dict) else str(app.ui)
    assert html.index("Validation du pays") < html.index("À propos")
    assert "--tbs-papier" in SUITE_CSS.read_text() and "Public Policy Lab" in html


def test_extra_panels_refuse_bare_nav_items(country):
    pytest.importorskip("shiny")
    from shiny import ui

    from openfisca_policy_app.shiny.app import create_app

    with pytest.raises(TypeError):
        create_app(country, "fr", extra_panels=[ui.nav_panel("x", "y")])


def test_generic_tabs_hidden_keep_only_the_panels_and_about(country):
    pytest.importorskip("shiny")
    from shiny import ui

    from openfisca_policy_app.shiny.app import create_app
    from openfisca_policy_app.shiny.panels import Panel

    app = create_app(country, "fr", extra_panels=[Panel(nav=ui.nav_panel("Tableau du pays", "x"))],
                     generic_tabs=False)
    html = str(app.ui["html"]) if isinstance(app.ui, dict) else str(app.ui)
    assert "Tableau du pays" in html and "À propos" in html
    assert "Référence" not in html and 'id="variant"' not in html and 'id="simulate"' not in html
    with pytest.raises(ValueError):
        create_app(country, "fr", extra_panels=[], generic_tabs=False)


def test_installed_panels_read_by_country_name(country, monkeypatch):
    pytest.importorskip("shiny")
    from shiny import ui

    from openfisca_policy_app.shiny import app as app_module
    from openfisca_policy_app.shiny import panels as panels_module
    from openfisca_policy_app.shiny.panels import GROUP, Panel

    class EntryPoint:
        def __init__(self, name):
            self.name = name

        def load(self):
            return lambda language: [Panel(nav=ui.nav_panel(f"Pages de {self.name} ({language})", "x"))]

    monkeypatch.setattr(panels_module, "entry_points",
                        lambda group: [EntryPoint("fake"), EntryPoint("other")] if group == GROUP else [])
    monkeypatch.setattr(app_module, "load_country", lambda name, language: country)
    monkeypatch.setenv("POLICY_APP_COUNTRY", "fake")
    monkeypatch.setenv("POLICY_APP_BACKGROUND", "0")
    app = app_module.create_app(language="fr")
    html = str(app.ui["html"]) if isinstance(app.ui, dict) else str(app.ui)
    assert "Pages de fake (fr)" in html and "Pages de other" not in html


@pytest.mark.parametrize("language", ["en", "es", "ar"])
def test_every_language_is_complete_with_the_same_placeholders(language):
    import string

    from openfisca_policy_app.engine import ENGINE_CATALOG

    def fields(text):
        return sorted(f[1] for f in string.Formatter().parse(text) if f[1])

    for catalog in (ENGINE_CATALOG, SHINY_CATALOG):
        assert catalog.missing(language) == []
        reference = catalog.texts[catalog.default_language]
        assert [k for k in reference if fields(reference[k]) != fields(catalog.texts[language][k])] == []


def _page(app, query=""):
    from starlette.testclient import TestClient

    response = TestClient(app).get("/" + (f"?{query}" if query else ""))
    assert response.status_code == 200
    return response.text


def test_one_language_keeps_a_static_page_without_switcher(country):
    pytest.importorskip("shiny")
    from openfisca_policy_app.shiny.app import create_app

    app = create_app(country, "fr")
    assert not callable(app.ui)
    assert "suite-langues" not in _page(app) and 'dir="rtl"' not in _page(app)


def test_page_declares_an_empty_icon(country):
    """No request for /favicon.ico (404 in the browser console otherwise)."""
    pytest.importorskip("shiny")
    from openfisca_policy_app.shiny.app import create_app

    assert '<link rel="icon" href="data:,"' in _page(create_app(country, "fr"))
    assert '<link rel="icon" href="data:,"' in _page(create_app(country, languages=["fr", "ar"]), "lang=ar")


def test_visitor_language_chosen_by_query(country):
    pytest.importorskip("shiny")
    from openfisca_policy_app.shiny.app import create_app

    app = create_app(country, languages=["fr", "ar"])
    assert callable(app.ui)
    french, arabic, unknown = _page(app), _page(app, "lang=ar"), _page(app, "lang=xx")
    assert "Simuler une réforme" in french and 'lang="fr"' in french and 'dir="rtl"' not in french
    assert "محاكاة إصلاح" in arabic and 'lang="ar"' in arabic and 'dir="rtl"' in arabic
    assert "Simuler une réforme" in unknown and "محاكاة" not in unknown
    assert 'href="?lang=ar"' in french and "العربية" in french and "suite-langue active" in arabic


def test_languages_from_environment(country, monkeypatch):
    from openfisca_policy_app.shiny.app import offered_languages

    monkeypatch.setenv("POLICY_APP_LANGUAGES", "fr, ar")
    monkeypatch.setenv("POLICY_APP_LANGUAGE", "en")
    assert offered_languages() == ["fr", "ar"]
    assert offered_languages("ar") == ["ar", "fr"]
    monkeypatch.delenv("POLICY_APP_LANGUAGES")
    assert offered_languages() == ["en"]


def test_about_links_only_when_the_country_declares_some(country):
    pytest.importorskip("shiny")
    from openfisca_policy_app.shiny.app import about_links

    def t(key):
        return {"about.links": "Liens"}[key]

    assert country.links("fr") == []
    assert about_links(country, "fr", t) is None

    class Linked(type(country)):
        def links(self, language=None):
            return [("Paramètres", "https://parameters.example.org/")]

    html = str(about_links(Linked(), "fr", t))
    assert "Liens" in html and 'href="https://parameters.example.org/"' in html and 'target="_blank"' in html


def test_survey_choice_defaults_to_the_survey_year(country):
    assert country.survey_years == ()
    assert country.dataset_year(Options(year=country.survey_year + 5)) == country.survey_year
    assert country.survey_label(2021) == "2021"


def test_survey_choice_sets_the_year_of_data_and_legislation(country):
    country.survey_years = (country.survey_year - 1, country.survey_year)
    assert country.dataset_year(Options(year=country.survey_year - 1)) == country.survey_year - 1
    assert country.dataset_year(country.default_options()) == country.survey_year


def test_app_offers_the_survey_choice_only_when_several_years(country):
    pytest.importorskip("shiny")
    from openfisca_policy_app.shiny.app import create_app

    assert 'id="survey_year"' not in _page(create_app(country, "fr"))
    country.survey_years = (country.survey_year - 1, country.survey_year)
    page = _page(create_app(country, "fr"))
    assert 'id="survey_year"' in page and f'value="{country.survey_year - 1}"' in page
    # The editor follows the chosen year: rendered by the server, not in the static page.
    assert 'id="legislation_editor"' in page and params.field_id("taxes.vat.rate") not in page


def test_about_hides_the_survey_year_without_microdata(country):
    from openfisca_policy_app.shiny.app import dataset_rows

    options = country.default_options()
    class Versioned(type(country)):
        def data_fingerprint(self, options):
            return "survey-2024-abc"

    rows = dict(dataset_rows(Versioned(), options, lambda key: key))
    assert rows["about.legislation_year"] == str(country.year(options))
    assert rows["about.survey_year"] == str(country.dataset_year(options))
    assert rows["about.dataset"] == "survey-2024-abc"

    class NoData(type(country)):
        def data_fingerprint(self, options):
            return None

    rows = dict(dataset_rows(NoData(), options, lambda key: key))
    assert "about.survey_year" not in rows and rows["about.dataset"] == "about.none"

    class Declared(type(country)):          # unversioned data declared to the deployment: survey year kept
        def data_files(self):
            return {"survey": "/data/survey.parquet"}

    assert country.data_fingerprint(options) == "" and country.data_files() == {}
    assert "about.survey_year" not in dict(dataset_rows(country, options, lambda key: key))
    assert "about.survey_year" in dict(dataset_rows(Declared(), options, lambda key: key))


def test_open_and_microdata_instances_link_to_each_other(country, monkeypatch):
    """One address per country (LAB-29): each instance links to the other, the visitor's language kept."""
    pytest.importorskip("shiny")
    from openfisca_policy_app.shiny.app import create_app

    assert "suite-instance" not in _page(create_app(country, "fr"))
    monkeypatch.setenv("POLICY_APP_MICRODATA_URL", "/donnees/")
    page = _page(create_app(country, languages=["fr", "ar"]), "lang=ar")
    assert 'href="/donnees/?lang=ar"' in page and "تحليلات البيانات الجزئية" in page
    monkeypatch.delenv("POLICY_APP_MICRODATA_URL")
    monkeypatch.setenv("POLICY_APP_TYPICAL_URL", "/?x=1")
    page = _page(create_app(country, "fr"))
    assert 'href="/?x=1&amp;lang=fr"' in page and "Cas types (accès libre)" in page


@pytest.mark.parametrize("simulator", [False, True])
def test_page_is_one_document_with_h1_and_main(country, simulator):
    """Audit F-10: one <html> carrying lang (and dir), one h1, one main landmark; Shiny loaded once."""
    pytest.importorskip("shiny")
    import re

    from starlette.testclient import TestClient

    from openfisca_policy_app.shiny.app import create_app

    if simulator:
        from tests.fake_typical import FakeTypicalCountry
        country = FakeTypicalCountry()
    app = create_app(country, languages=["fr", "ar"], simulator=simulator)
    for query, root in (("", '<html lang="fr">'), ("lang=ar", '<html lang="ar" dir="rtl">')):
        html = _page(app, query)
        assert re.findall(r"<html\b[^>]*>", html) == [root]
        assert html.startswith("<!DOCTYPE html>") and '<meta charset="utf-8"/>' in html
        assert html.count("<h1") == 1 and "Public Policy Lab" in html.split("<h1", 1)[1].split("</h1>")[0]
        assert html.count("<main") + html.count('role="main"') == 1
        assert html.count('jquery-3.6.0.min.js"') == 1 and html.count('shiny.min.js"') == 1
        assert "policy-app-dependencies" not in html
        for path in re.findall(r'(?:src|href)="(lib/[^"]+)"', html):     # suite.css nested in head_content
            assert TestClient(app).get("/" + path).status_code == 200, path
