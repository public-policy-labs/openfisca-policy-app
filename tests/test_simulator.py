"""Simulator mode (0.18, step 1 of the individual simulator template): the typical households tab alone."""

import pytest

from tests.fake_country import COUNTRY as PLAIN
from tests.fake_typical import COUNTRY

pytest.importorskip("shiny")


def _page(app, query=""):
    from starlette.testclient import TestClient

    response = TestClient(app).get("/" + (f"?{query}" if query else ""))
    assert response.status_code == 200
    return response.text


def test_simulator_shows_the_typical_tab_and_about_only():
    from shiny import ui

    from openfisca_policy_app.shiny.panels import Panel
    from openfisca_policy_app.simulator import create_simulator_app

    class WithPanel(type(COUNTRY)):
        def extra_panels(self, language):
            return [Panel(nav=ui.nav_panel("Tableau du pays", "x"))]

    html = _page(create_simulator_app(WithPanel(), "fr"))
    assert html.index("Cas types") < html.index("À propos")
    assert "Tableau du pays" not in html                          # no country panel
    assert 'id="simulate"' not in html and 'id="variant"' not in html and 'id="survey_year"' not in html
    assert 'id="th_composition" class="collapse show"' in html    # composition form open from the start
    assert '<option value="__custom__" selected="">' in html         # custom case by default
    assert "th_field_children" in html


def test_lab_tab_unchanged():
    from openfisca_policy_app.shiny.app import create_app

    html = _page(create_app(COUNTRY, "fr"))
    assert 'id="th_composition" class="collapse"' in html and '<option value="__custom__" selected="">' not in html


def test_simulator_in_arabic_right_to_left_and_complete():
    from openfisca_policy_app.shiny.texts import SHINY_CATALOG
    from openfisca_policy_app.simulator import create_simulator_app

    app = create_simulator_app(COUNTRY, languages=["fr", "ar"])
    arabic = _page(app, "lang=ar")
    assert 'lang="ar"' in arabic and "dir', 'rtl'" in arabic and 'href="?lang=fr"' in arabic
    assert SHINY_CATALOG.missing("ar") == [] and SHINY_CATALOG.missing("fr") == []


def test_simulator_needs_the_typical_households_contract():
    from openfisca_policy_app.simulator import create_simulator_app

    with pytest.raises(ValueError, match="typical households"):
        create_simulator_app(PLAIN, "fr")


def test_simulator_module_runs_as_main(monkeypatch):
    import openfisca_policy_app.simulator as S

    served = {}

    class Fake:
        starlette_app = object()

        def run(self, host, port):
            served.update(host=host, port=port)

    monkeypatch.setattr(S, "create_simulator_app", lambda: Fake())
    S.main(["--port", "8123"])
    assert served == {"host": "127.0.0.1", "port": 8123}


def test_wage_slider_uses_the_thousands_separator_of_the_language():
    """Audit F-15: the slider wrote « 4,600 » in French (ion.rangeSlider's default separator)."""
    from openfisca_policy_app.shiny.app import create_app

    def separator(language):
        html = _page(create_app(COUNTRY, language))
        tag = html[html.index('id="th_cursor"'):]
        return tag[tag.index('data-prettify-separator="') + 25:].split('"', 1)[0]

    assert separator("fr") == "\u202f"
    assert separator("en") == ","
