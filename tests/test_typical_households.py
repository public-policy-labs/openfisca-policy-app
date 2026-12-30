import numpy as np
import pytest

from openfisca_policy_app.engine import typical_households as T
from openfisca_policy_app.engine.typical_households import CascadeError, Step, as_dicts
from tests.fake_country import COUNTRY as PLAIN
from tests.fake_typical import COUNTRY, MINIMUM_WAGE


def household():
    return COUNTRY.typical_households(COUNTRY.default_options(), "en")["family"]


def grid(maximum=10):
    return T.wage_grid(T.wage_axis(COUNTRY, None).base, maximum)


def test_supported():
    assert T.supported(COUNTRY)
    assert not T.supported(PLAIN)
    assert T.readings(PLAIN, "fr") == {"ceq": "ceq"}
    assert T.wage_axis(PLAIN, None).base == 1.0


def test_grid_cascades_are_checked():
    cascades = T.grid_cascades(COUNTRY, household(), grid(), None, "ceq")
    assert len(cascades) == T.N_POINTS
    assert cascades[0][0]["amount"] == 0.0
    assert grid()[-1] == pytest.approx(10 * MINIMUM_WAGE)


def test_grid_cascades_translated():
    class Translating(type(COUNTRY)):
        def label(self, key, language=None, **values):
            return {"Gross wage": "Salaire brut", "similar households": "ménages semblables"}.get(key, key)

    cascade = T.grid_cascades(Translating(), household(), [MINIMUM_WAGE], None, "ceq", language="fr")[0]
    labels = [s["label"] for s in cascade]
    assert labels[0] == "Salaire brut" and "Net wage" in labels
    assert cascade[5]["imputed"] == "ménages semblables"
    assert cascade[1]["components"][0]["label"] == "− Pension"


@pytest.mark.parametrize("steps, message", [
    ([Step("a", "A", 1, "relative")], "not absolute"),
    ([Step("a", "A", 1, "absolute"), Step("b", "A", 0, "total")], "not unique"),
    ([Step("a", "A", 10, "absolute"), Step("t", "− T", -5, components=(Step("x", "x", -1),))], "sum to"),
    ([Step("a", "A", 10, "absolute"), Step("v", "− V", -1, imputed="survey"), Step("t", "− T", -1)],
     "after an imputed"),
    ([Step("a", "A", 10, "absolute", imputed="survey"), Step("v", "− V", -1, imputed="survey")], "no income"),
    ([Step("a", "A", 10, "absolute"), Step("v", "− V", -1, imputed="survey"), Step("b", "B", 0, "total")], None),
])
def test_check_cascade(steps, message):
    if message is None:
        T.check_cascade(as_dicts(steps))
    else:
        with pytest.raises(CascadeError, match=message):
            T.check_cascade(as_dicts(steps))


def test_check_grid_needs_same_keys():
    a = as_dicts([Step("a", "A", 1, "absolute")])
    b = as_dicts([Step("b", "A", 1, "absolute")])
    with pytest.raises(CascadeError, match="differ"):
        T.check_grid([a, b])


def test_unfold_keeps_running_sums():
    steps = as_dicts(COUNTRY.cascade(household(), 1000))
    folded, unfolded = T.unfold(steps, ()), T.unfold(steps, T.ALL)
    assert T.cumulative(folded)[-1] == pytest.approx(T.cumulative(unfolded)[-1])
    assert [s["label"] for s in unfolded][1:3] == ["− Pension", "− Health"]
    component = unfolded[1]
    assert T.toggle({"contributions"}, component) == set()
    assert T.toggle(set(), folded[1]) == {"contributions"}


def test_segment_and_rate_target():
    steps = as_dicts(COUNTRY.cascade(household(), 1000))
    concepts = T.concepts_of(steps)
    assert concepts == ["Gross wage", "Net wage", "Disposable income", "Consumable income"]
    segment = T.read_segment(concepts, "Net wage", "Gross wage")        # reversed: end at the last income
    assert segment == ("Net wage", "Consumable income")
    assert T.segment_choices(concepts, segment) == (concepts[:-1], concepts[2:])
    part = T.truncate(steps, segment)
    assert part[0]["measure"] == "absolute" and part[0]["amount"] == pytest.approx(T.cumulative(steps)[2])
    assert T.rate_target(steps, segment) == "Disposable income"      # never beyond disposable income
    assert T.rate_target(steps, ("Gross wage", "Net wage")) == "Net wage"
    assert T.truncate(steps, ("Missing", "Net wage")) is None


def test_stale_segment_from_another_reading():
    """A segment kept from another reading names incomes the cascade lacks: no ValueError (lab-tunisia, 25/12)."""
    steps = as_dicts(COUNTRY.cascade(household(), 1000))
    concepts = T.concepts_of(steps)
    assert T.current_segment(concepts, ("Labour cost", "Market income")) == (concepts[0], concepts[-1])
    assert T.current_segment(concepts, ("Net wage", "Market income")) == ("Net wage", concepts[-1])
    assert T.current_segment(concepts, ("Net wage", "Disposable income")) == ("Net wage", "Disposable income")
    assert T.current_segment([], ("Labour cost", "Net wage")) is None
    assert T.rate_target(steps, ("Labour cost", "Consumable income")) == "Consumable income"


def test_rates_along_the_grid():
    cascades = T.grid_cascades(COUNTRY, household(), grid(), None, "ceq")
    concepts, areas = T.curves_and_areas(cascades)
    average, marginal = T.average_marginal_rates(concepts["Gross wage"], concepts["Disposable income"])
    assert np.isnan(average[0]) and average[-1] == pytest.approx(100 * (1 - concepts["Disposable income"][-1]
                                                                        / concepts["Gross wage"][-1]))
    assert marginal[0] == pytest.approx(10.0)                         # contributions only, below the allowance
    assert marginal[-1] == pytest.approx(28.0)                        # 10 % + 20 % of the remaining 90 %
    assert [a["imputed"] for a in areas][-1] == "similar households"
    lo, hi = T.rate_range(average, marginal)
    assert lo < -20 and hi > 60


def test_browser_grid_and_ranges():
    cascades = [T.unfold(c, ()) for c in T.grid_cascades(COUNTRY, household(), grid(), None, "ceq")]
    always = T.displayed_labels(cascades)
    sent = T.browser_grid(grid(), cascades, always=always)
    assert sent is not None and len(sent["y"]) == T.N_POINTS
    assert sent["concepts"][-1] == "Consumable income"
    low, high = T.bounds_per_point([cascades], T.N_POINTS)
    ranges = T.ranges_per_point(grid(), low, high, MINIMUM_WAGE)
    assert ranges[0] == ranges[10]                                    # same tier (below 2 minimum wages)
    assert ranges[-1][1] > ranges[0][1]


def test_waterfall_values_mark_imputed_steps():
    steps = T.unfold(as_dicts(COUNTRY.cascade(household(), 1000)), ())
    v = T.waterfall_values(steps, hints={"imputed": "imputed"})
    assert v["patterns"][-2:] == ["/", ""]
    assert "imputed : similar households" in v["hovertext"][-2]


def test_household_key_and_fields():
    a = T.TypicalHousehold("A", {"wage": 500.0001, "children": 2}, 500.0001)
    b = T.TypicalHousehold("B", {"children": 2, "wage": 500.0}, 500.0)
    assert a.key() == b.key()
    with pytest.raises(ValueError):
        T.Field("x", "X", "select")
    with pytest.raises(ValueError):
        Step("x", "X", 0, "other")
    with pytest.raises(ValueError):
        COUNTRY.typical_household({"children": -1}, None)


def test_read_max():
    assert T.read_max("abc", 10) == 10
    assert T.read_max(1000, 10) == T.MAX_MAX
    assert T.read_max(0, 10) == T.MIN_MAX


def test_tab_built_before_about_and_keys_in_catalog():
    pytest.importorskip("shiny")
    import pathlib
    import re

    from openfisca_policy_app.shiny.app import create_app
    from openfisca_policy_app.shiny.texts import SHINY_CATALOG

    app = create_app(COUNTRY, "fr")
    html = str(app.ui["html"]) if isinstance(app.ui, dict) else str(app.ui)
    assert html.index("Cas types") < html.index("À propos")
    assert "th_field_children" in html and "th_grid" in html
    assert "Cas types" not in str(create_app(PLAIN, "fr").ui)
    source = (pathlib.Path(T.__file__).parents[1] / "shiny" / "typical_households.py").read_text()
    keys = set(re.findall(r'\bt\("(typical\.[a-z_.]+)"', source))
    assert keys and sorted(keys - SHINY_CATALOG.keys()) == []


def test_tab_placed_by_the_country():
    """0.9.1: the placeholder TYPICAL_HOUSEHOLDS puts the tab after the country's dashboard (landing page when the
    generic tabs are hidden); without it, the tab comes before the country's panels."""
    pytest.importorskip("shiny")
    from shiny import ui

    from openfisca_policy_app.shiny.app import create_app
    from openfisca_policy_app.shiny.panels import TYPICAL_HOUSEHOLDS, Panel

    def html(panels, **kwargs):
        app = create_app(COUNTRY, "fr", extra_panels=panels, **kwargs)
        return str(app.ui["html"]) if isinstance(app.ui, dict) else str(app.ui)

    board, other = Panel(nav=ui.nav_panel("Tableau du pays", "x")), Panel(nav=ui.nav_panel("Autre page", "y"))
    h = html([board, TYPICAL_HOUSEHOLDS, other], generic_tabs=False)
    assert h.index("Tableau du pays") < h.index("Cas types") < h.index("Autre page") < h.index("À propos")
    h = html([board, other])
    assert h.index("Cas types") < h.index("Tableau du pays")
    assert "Cas types" not in str(create_app(PLAIN, "fr", extra_panels=[board, TYPICAL_HOUSEHOLDS]).ui)


def test_figures_and_table():
    pytest.importorskip("plotly")
    from openfisca_policy_app.shiny import typical_households as P

    texts = {"y_amount": "XX$", "y_share": "%", "net": "Net", "average": "Avg", "marginal": "Marg",
             "rates_title": "{start} → {end}"}
    axis = T.wage_axis(COUNTRY, None)
    cascades = [T.unfold(c, ()) for c in T.grid_cascades(COUNTRY, household(), grid(), None, "ceq")]
    steps = cascades[30]
    fig = P.waterfall_figure(steps, "title", 1, None, T.displayed_labels(cascades), {}, frozenset(), "fr", "XX$",
                             {})
    assert list(fig.data[0].marker.pattern.shape)[-2] == "/"
    for mode in P.MODES:
        side = P.side_figure(grid(), cascades, mode, axis, 1500.0, "side", 10, {}, frozenset(), "en", texts)
        assert side.layout.shapes[0].x0 == 1500.0
    concepts, _ = T.curves_and_areas(cascades)
    rates = P.rates_figure(grid(), concepts["Gross wage"], concepts["Disposable income"], "Gross wage",
                           "Disposable income", "wage", axis, None, 10, "fr", texts)
    assert rates.layout.title.text == "Gross wage → Disposable income"
    # wage axes of the side view and of the rates figure aligned: same range, same margins (for each mode)
    for mode in P.MODES:
        side = P.side_figure(grid(), cascades, mode, axis, None, "side", 10, {}, frozenset(), "en", texts)
        rates = P.rates_figure(grid(), concepts["Gross wage"], concepts["Disposable income"], "Gross wage",
                               "Disposable income", "wage", axis, None, 10, "fr", texts, P.side_right_margin(mode))
        assert tuple(side.layout.xaxis.range) == tuple(rates.layout.xaxis.range) == (grid()[0], grid()[-1])
        assert (side.layout.margin.l, side.layout.margin.r) == (rates.layout.margin.l, rates.layout.margin.r)
    table = P.steps_table(steps, P.Texts(lambda key, **v: key + str(v), "XX$"))
    assert len(table) == len(steps) and "imputed" in table.iloc[-2, 3]


def test_compare_aligns_baseline_and_reform():
    base = T.unfold(T.grid_cascades(COUNTRY, household(), [3 * MINIMUM_WAGE], None, "ceq")[0], ())
    reform = [dict(s) for s in base]
    reform.insert(2, {**reform[1], "key": "new", "path": "new", "amount": -5.0})
    rows = T.compare(base, reform)
    assert [r["step"]["path"] for r in rows][:2] == ["gross", "contributions"]
    assert rows[0]["delta"] == 0.0 and rows[-1]["step"]["path"] == "new" and rows[-1]["baseline"] == 0.0
    net = next(r for r in rows if r["step"]["path"] == "net")
    assert net["delta"] == pytest.approx(-5.0)           # totals are running sums


def test_reform_in_typical_cascades_built_from_the_edited_fields():
    """0.10: the fields of ``parameter_sections`` (same as the reform tab), read back as changes, give the Reform
    class passed to the adapter; no survey involved."""
    from openfisca_policy_app.engine import reform_class
    from openfisca_policy_app.shiny import params
    from openfisca_policy_app.shiny import typical_households as P
    from openfisca_policy_app.shiny.texts import interface_texts

    fields = P.reform_fields(COUNTRY, "fr", interface_texts(COUNTRY))
    rate = next(f for f in fields if f.path == "taxes.income_tax.brackets[1].rate")
    year = COUNTRY.year(COUNTRY.default_options())
    shown = {P.PREFIX + f.id: f.displayed for f in fields} | {P.PREFIX + rate.id: 30}
    changes, errors = params.read_changes(list(fields), {f.id: shown[P.PREFIX + f.id] for f in fields},
                                          COUNTRY.reference_system(), year, "fr")
    assert changes == {rate.path: pytest.approx(0.30)} and errors == []
    h, w = household(), [4 * MINIMUM_WAGE]
    base = T.grid_cascades(COUNTRY, h, w, None, "ceq")[0]
    reform = T.grid_cascades(COUNTRY, h, w, None, "ceq", reform=reform_class(changes, year))[0]
    rows = {r["step"]["key"]: r for r in T.compare(T.unfold(base, ()), T.unfold(reform, ()))}
    assert rows["tax"]["delta"] < 0 and rows["disposable"]["delta"] == pytest.approx(rows["tax"]["delta"])
    assert rows["gross"]["delta"] == 0
    texts = P.Texts(lambda key, **v: key, "XX$")
    table = P.comparison_table(T.unfold(base, ()), T.unfold(reform, ()), texts)
    assert list(table.columns) == ["typical.column.step", "typical.column.baseline", "typical.column.reform",
                                   "typical.column.delta"]
    _, errors = params.read_changes(list(fields), {rate.id: 150}, COUNTRY.reference_system(), year, "fr")
    assert errors                                         # validated as in the reform tab


def test_difference_of_reform_and_baseline_on_the_grid():
    """0.24: figures in difference (reform − baseline): a valid grid whose incomes and areas are the differences of
    the two grids, the components unfolded too."""
    from openfisca_policy_app.engine import reform_class

    year = COUNTRY.year(COUNTRY.default_options())
    reform = reform_class({"taxes.income_tax.brackets[1].rate": 0.30}, year)
    h, w = household(), [0.0, 2 * MINIMUM_WAGE, 4 * MINIMUM_WAGE]
    base = T.grid_cascades(COUNTRY, h, w, None, "ceq")
    reformed = T.grid_cascades(COUNTRY, h, w, None, "ceq", reform=reform)
    diff = [T.difference(b, r) for b, r in zip(base, reformed, strict=True)]
    T.check_grid(diff)
    for u in ((), T.ALL):
        cb, ab = T.curves_and_areas([T.unfold(c, u) for c in base])
        cr, ar = T.curves_and_areas([T.unfold(c, u) for c in reformed])
        cd, ad = T.curves_and_areas([T.unfold(c, u) for c in diff])
        for n in cb:
            assert cd[n] == pytest.approx(cr[n] - cb[n])
        for a, b, r in zip(ad, ab, ar, strict=True):
            assert a["amount"] == pytest.approx(r["amount"] - b["amount"])
    rows = {r["step"]["key"]: r for r in T.compare(T.unfold(base[2], ()), T.unfold(reformed[2], ()))}
    by_key = {s["key"]: s for s in diff[2]}
    assert by_key["tax"]["amount"] == pytest.approx(rows["tax"]["delta"]) and rows["tax"]["delta"] < 0
    i = [s["key"] for s in diff[2]].index("disposable")
    assert T.cumulative(diff[2])[i] == pytest.approx(rows["disposable"]["delta"])
    # a step of one side only: counted 0 on the other, placed after its predecessor
    extra = [*base[2][:2], {**base[2][1], "key": "new", "amount": -7.0, "components": []}, *base[2][2:]]
    d = T.difference(base[2], extra)
    assert [s["key"] for s in d] == [s["key"] for s in extra] and d[2]["amount"] == -7.0
    assert [s["amount"] for s in T.difference(extra, base[2]) if s["key"] == "new"] == [7.0]


def test_reform_block_in_the_tab_without_generic_tabs():
    pytest.importorskip("shiny")
    from openfisca_policy_app.shiny import params
    from openfisca_policy_app.shiny import typical_households as P
    from openfisca_policy_app.shiny.app import create_app
    from openfisca_policy_app.shiny.panels import TYPICAL_HOUSEHOLDS

    app = create_app(COUNTRY, "es", extra_panels=[TYPICAL_HOUSEHOLDS], generic_tabs=False)
    html = str(app.ui["html"]) if isinstance(app.ui, dict) else str(app.ui)
    assert "th_reform_apply" in html and P.PREFIX + params.field_id("taxes.vat.rate") in html
    assert 'id="simulate"' not in html and "Casos tipo" in html

    class NoReform(type(COUNTRY)):
        typical_reform = False

    html = str(create_app(NoReform(), "fr").ui)
    assert "th_reform_apply" not in html and 'id="simulate"' in html
