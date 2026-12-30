"""« Typical households » tab: a fictitious household, the cascade of its incomes (waterfall), the same cascade
along a grid of the varying income (« side view ») and the average and marginal rates of a segment.

Shown when the adapter implements the contract of :mod:`openfisca_policy_app.engine.typical_households`
(:func:`panel`, inserted by :func:`~openfisca_policy_app.shiny.app.create_app` before « About »). The interface
and the mechanics are generic; the households, fields, labels and computation are the country's. Taken from the
Tunisian app (``ceq-tunisie-shiny``, ``cas_types.py`` and ``www/cas_types.js``, 11-17/12/2026): sliding on the side
view or the slider updates the waterfall in the browser from precomputed grid points (``www/typical_households.js``),
without simulation; the waterfall axis moves only past 2, 4, 6… references; imputed steps are hatched and the
rates stop at disposable income.

Reform (0.10): when the country declares ``parameter_sections``, a « Reform » block edits them as in the reform
tab (same fields, validation and ``Reform`` class, :mod:`openfisca_policy_app.shiny.params`,
:func:`openfisca_policy_app.engine.reform.reform_class`); the case is then computed under the law in force and under
the reform, and the table shows baseline, reform and difference. No survey is needed: the adapter receives the
reform through ``typical_cascades(..., reform=...)``. A country opts out with ``typical_reform = False``.

Ids are prefixed ``th_`` (parameter inputs: ``th_`` + :func:`~openfisca_policy_app.shiny.params.field_id`).
"""

from __future__ import annotations

import dataclasses
import textwrap
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from shiny import reactive, render, ui

from openfisca_policy_app.engine import typical_households as T
from openfisca_policy_app.engine.formatting import DEFAULT_LANGUAGE, SEPARATORS, format_number
from openfisca_policy_app.engine.reform import reform_class
from openfisca_policy_app.shiny import display, figures, params, scenario
from openfisca_policy_app.shiny.panels import Panel

CUSTOM = "__custom__"
PREFIX = "th_"                              # of the parameter inputs of the reform block
JS = Path(__file__).resolve().parent / "www" / "typical_households.js"
MODES = ("amounts", "rates")
ABSCISSAS = ("wage", "start")
CSS = """
.th-pill { display: inline-flex; align-items: center; gap: .35rem; font-size: .8rem; padding: .1rem .55rem;
  border: 1px solid var(--bs-border-color); border-radius: 1rem; background: transparent; color: inherit; }
.th-pill:hover { border-color: var(--bs-secondary-color); }
.th-pill .th-dot { width: .75rem; height: .75rem; border-radius: 50%; display: inline-block; }
.th-pill.masked { opacity: .45; text-decoration: line-through; }
.th-pill.outside { opacity: .3; cursor: not-allowed; }
.th-pill:disabled:not(.outside) { cursor: default; color: inherit; }
.th-config > .card-body { padding: .5rem .75rem; display: flex; flex-direction: column; gap: .4rem; }
.th-config .form-group, .th-config .shiny-input-container { margin-bottom: 0; }
.th-config .control-label, .th-config .form-label { font-size: .75rem; margin-bottom: .1rem;
  color: var(--bs-secondary-color); }
.th-config .form-select, .th-config .form-control { font-size: .85rem; padding-top: .2rem; padding-bottom: .2rem;
  min-height: 0; }
.th-config .radio-inline, .th-config .checkbox label, .th-config .form-check-label { font-size: .85rem;
  margin-bottom: 0; }
.th-config .btn-sm { padding: .2rem .6rem; }
.th-config .th-segment .shiny-input-container { display: flex; align-items: center; column-gap: .4rem;
  width: auto !important; }
.th-config .th-segment .form-select { width: 180px; }
.th-config .th-segment .control-label { margin-bottom: 0; font-size: .85rem; white-space: nowrap; }
.th-composition { border-top: 1px solid var(--bs-border-color); padding-top: .5rem; margin-top: .1rem; }
.th-incomes { border-top: 1px solid var(--bs-border-color); padding-top: .35rem; }
/* track of the slider aligned on the wage axis of the side view and of the rates figure (margins set by
   www/typical_households.js) */
.th-cursor span[class*="irs--"] { margin-left: var(--th-cursor-left, 0px); margin-right: var(--th-cursor-right, 0px); }
""" + "".join(
    # dark mode: the blues of the incomes lightened (the first three fell under 3:1 on the dark background)
    f'[data-bs-theme="dark"] .th-dot[style*="{dark}"] {{ background: {light} !important; }}\n'
    for dark, light in zip(T.BLUES, ("#3f7fc0", "#4b8dcc", "#5799d6", "#64a6df", "#73b3e8", "#84c1f0", "#98cff6"),
                           strict=True))


#: Margins of the side view and of the rates figure: same left and right margins and same wage range, so that their
#: wage axes are aligned (and the slider on them, ``www/typical_households.js``). Right: room for the end labels of
#: the side view (amounts).
LEFT_MARGIN, LABELS_RIGHT_MARGIN, RIGHT_MARGIN = 80, 120, 20


def side_right_margin(mode: str) -> int:
    """Right margin of the side view (and of the rates figure, aligned on it) for ``mode``."""
    return LABELS_RIGHT_MARGIN if mode == "amounts" else RIGHT_MARGIN


def line(x: float) -> dict:
    """Vertical line at the wage of the case (solid; the browser dots it while previewing)."""
    return {"type": "line", "xref": "x", "yref": "paper", "x0": float(x), "x1": float(x), "y0": 0, "y1": 1,
            "line": {"color": T.CONCEPT_COLOR, "width": 2, "dash": "solid"}}


def x_of(points) -> float | None:
    if points is None or len(points) == 0 or "x" not in points:
        return None
    x = points["x"].iloc[0]
    return None if pd.isna(x) else float(x)


# --- Figures (plain go.Figure, testable without Shiny) -------------------------------------------------------------

def waterfall_figure(steps, title: str, token: int, value_range, always, colors, hidden, language: str,
                     y_title: str, hints: dict) -> go.Figure:
    v = T.waterfall_values(steps, token, always, colors, hidden, hints, lambda x: format_number(x, language, 0))
    fig = go.Figure(go.Bar(
        x=v["x"], y=v["y"], base=v["base"], text=v["text"], customdata=v["customdata"], hovertext=v["hovertext"],
        textposition="outside", cliponaxis=False,
        marker={"color": v["colors"], "line": {"width": 0}, "pattern": {"shape": v["patterns"], "solidity": 0.35}},
        hovertemplate="%{x}<br>%{y:,.0f}%{hovertext}<extra></extra>"))
    fig.update_layout(title=title, height=500, margin={"t": 60, "b": 40}, showlegend=False, bargap=0.25,
                      yaxis_title=y_title, separators=figures.separators(language))
    fig.update_xaxes(tickfont={"size": 10}, tickangle=-35, automargin=True, fixedrange=True)
    fig.update_yaxes(fixedrange=True)
    if value_range is not None:
        fig.update_yaxes(range=value_range, autorange=False)
    return fig


def end_labels(concepts: dict, colors: dict, x_end: float, height: float) -> list[dict]:
    """Annotations at the end of the income lines; equal incomes share one label (« A = B »)."""
    ends = sorted(((float(y[-1]), n) for n, y in concepts.items() if np.isfinite(y[-1])), reverse=True)
    groups: list[list] = []
    for y, n in ends:
        if groups and abs(groups[-1][0] - y) < height / 4:
            groups[-1][1].append(n)
        else:
            groups.append([y, [n]])
    out, floor = [], None
    for y, names in groups:
        lines = [w for n in names for w in textwrap.wrap(("= " if n != names[0] else "") + T.short_name(n), 22)]
        half = len(lines) * height / 2
        centre = y if floor is None else min(y, floor - half)
        floor = centre - half
        out.append({"x": x_end, "y": centre, "xref": "x", "yref": "y", "text": "<br>".join(lines),
                    "showarrow": False, "xanchor": "left", "xshift": 6, "align": "left", "yanchor": "middle",
                    "font": {"size": 10, "color": colors.get(names[0], T.CONCEPT_COLOR)}})
    return out


def wage_ticks(axis: T.WageAxis, maximum: float, language: str) -> dict:
    if not axis.reference:
        return {}
    k = T.ticks(maximum)
    label = axis.reference_label or ""
    return {"tickvals": k * axis.base,
            "ticktext": [f"{n} {label}<br>{format_number(n * axis.base, language, 0)}" for n in k]}


def side_figure(wages, cascades, mode: str, axis: T.WageAxis, cursor, title: str, maximum: float, colors: dict,
                hidden, language: str, texts: dict) -> go.Figure:
    """Curves of the incomes and areas of the instruments (``amounts``), or each instrument in % of the starting
    income (``rates``); vertical line at the wage of the case."""
    concepts, areas = T.visible_areas(cascades)
    area_colors = [colors.get(a["label"], d) for a, d in zip(areas, T.area_colors(areas), strict=True)]
    x = np.asarray(wages, dtype=float)
    fig, annotations = go.Figure(), []
    if mode == "amounts":
        for a, c in zip(areas, area_colors, strict=True):
            fig.add_trace(go.Scatter(x=x, y=a["low"], mode="lines", line={"width": 0}, showlegend=False,
                                     hoverinfo="skip"))
            fig.add_trace(go.Scatter(x=x, y=a["high"], mode="lines", line={"width": 0}, fill="tonexty",
                                     fillcolor=c, opacity=0.6, name=a["label"], customdata=a["amount"],
                                     fillpattern={"shape": "/", "solidity": 0.3} if a["imputed"] else None,
                                     hovertemplate="%{customdata:,.0f}<extra>" + a["label"] + "</extra>"))
        for n, y in concepts.items():
            fig.add_trace(go.Scatter(x=x, y=y, mode="lines", name=n, visible="legendonly" if n in hidden else True,
                                     line={"color": colors.get(n, T.CONCEPT_COLOR), "width": 2.5},
                                     hovertemplate="%{y:,.0f}<extra>" + n + "</extra>"))
        highs = [np.nanmax(a["high"]) for a in areas] + [np.nanmax(y) for y in concepts.values()] + [1.0]
        visible = {n: y for n, y in concepts.items() if n not in hidden}
        annotations = end_labels(visible, colors, float(x[-1]), 0.04 * float(max(highs)))
        fig.update_yaxes(title=texts["y_amount"])
    else:
        start = next(iter(concepts.values())) if concepts else np.zeros_like(x)
        with np.errstate(divide="ignore", invalid="ignore"):
            base = np.where(start > 0, start, np.nan)
            shares = {a["label"]: 100.0 * a["amount"] / base for a in areas}
        for (n, y), c in zip(shares.items(), area_colors, strict=True):
            fig.add_trace(go.Scatter(x=x, y=y, mode="lines", name=n, line={"color": c, "width": 2},
                                     hovertemplate="%{y:.1f} %<extra>" + n + "</extra>"))
        if shares:
            net = np.nansum(np.array(list(shares.values())), axis=0)
            net[np.isnan(next(iter(shares.values())))] = np.nan
            fig.add_trace(go.Scatter(x=x, y=net, mode="lines", name=texts["net"],
                                     line={"color": T.CONCEPT_COLOR, "width": 2.5, "dash": "dash"},
                                     hovertemplate="%{y:.1f} %<extra>" + texts["net"] + "</extra>"))
        fig.update_yaxes(title=texts["y_share"], ticksuffix=" %")
    fig.update_xaxes(tickangle=0, tickfont={"size": 9}, range=[float(x[0]), float(x[-1])],
                     **wage_ticks(axis, maximum, language))
    fig.update_layout(title=title, height=560, hovermode="x unified", dragmode=False,
                      separators=figures.separators(language),
                      legend={"orientation": "h", "y": -0.12, "yanchor": "top", "font": {"size": 10},
                              "entrywidth": 0.5, "entrywidthmode": "fraction"},
                      margin={"t": 50, "b": 20, "l": LEFT_MARGIN, "r": side_right_margin(mode)},
                      annotations=annotations,
                      shapes=[] if cursor is None else [line(cursor)])
    return fig


def rates_figure(wages, start, end, start_label: str, end_label: str, abscissa: str, axis: T.WageAxis, cursor,
                 maximum: float, language: str, texts: dict, right_margin: int = RIGHT_MARGIN) -> go.Figure:
    """Average and marginal rates from ``start`` to ``end`` along the grid; abscissa: the wage (``wage``, range and
    margins aligned on the side view, ``right_margin`` being its own) or the starting income (``start``)."""
    s, d = np.asarray(wages, dtype=float), np.asarray(start, dtype=float)
    average, marginal = T.average_marginal_rates(d, end)
    x = s if abscissa == "wage" else d
    middle = (x[:-1] + x[1:]) / 2.0
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=middle, y=marginal, mode="lines", name=texts["marginal"],
                             line={"color": T.REDS[0], "width": 2, "shape": "hv"},
                             hovertemplate="%{y:.1f} %<extra>" + texts["marginal"] + "</extra>"))
    fig.add_trace(go.Scatter(x=x, y=average, mode="lines", name=texts["average"],
                             line={"color": T.CONCEPT_COLOR, "width": 2.5},
                             hovertemplate="%{y:.1f} %<extra>" + texts["average"] + "</extra>"))
    if abscissa == "wage":
        fig.update_xaxes(tickangle=0, tickfont={"size": 9}, title=f"{axis.label} ({axis.unit})",
                         range=[float(s[0]), float(s[-1])], **wage_ticks(axis, maximum, language))
    else:
        fig.update_xaxes(title=T.short_name(start_label))
    fig.update_yaxes(title="%", ticksuffix=" %", range=T.rate_range(average, marginal), zeroline=True,
                     zerolinecolor="rgba(128,128,128,.6)", zerolinewidth=1)
    fig.update_layout(title=texts["rates_title"].format(start=T.short_name(start_label), end=T.short_name(end_label)),
                      height=420, hovermode="x unified", dragmode=False, separators=figures.separators(language),
                      legend={"orientation": "h", "y": -0.22, "yanchor": "top", "font": {"size": 10}},
                      margin={"t": 50, "b": 20, "l": LEFT_MARGIN, "r": right_margin},
                      shapes=[] if cursor is None else [line(cursor)])
    return fig


def steps_table(steps, t) -> pd.DataFrame:
    def source(s):
        if s.get("imputed"):
            return t("typical.source.imputed", method=s["imputed"])
        return t("typical.source.total") if s["measure"] == "total" else t("typical.source.computed")

    amounts = T.table_amounts(steps)
    return pd.DataFrame({
        t("typical.column.step"): [("↳ " * s.get("level", 0)) + s["label"] for s in steps],
        t("typical.column.year", currency=t.currency): [round(a) for a in amounts],
        t("typical.column.month", currency=t.currency): [round(a / 12) for a in amounts],
        t("typical.column.source"): [source(s) for s in steps]})


def comparison_table(baseline, reform, t) -> pd.DataFrame:
    """Steps of the case under the law in force and under the reform (yearly amounts) and their difference."""
    rows = T.compare(baseline, reform)
    return pd.DataFrame({
        t("typical.column.step"): [("↳ " * r["step"].get("level", 0)) + r["step"]["label"] for r in rows],
        t("typical.column.baseline", currency=t.currency): [round(r["baseline"]) for r in rows],
        t("typical.column.reform", currency=t.currency): [round(r["reform"]) for r in rows],
        t("typical.column.delta", currency=t.currency): [round(r["delta"]) for r in rows]})


def reform_fields(country, language: str, catalog) -> tuple:
    """Editable parameters offered in the tab (``()`` if none or if the country opts out)."""
    if not getattr(country, "typical_reform", True) or not country.parameter_sections:
        return ()
    year = country.year(country.default_options())
    return tuple(params.fields(country, country.reference_system(), year, language, catalog))


# --- Interface -----------------------------------------------------------------------------------------------------

def field_input(f: T.Field, value):
    id_ = f"th_field_{f.key}"
    value = f.default if value is None else value
    if f.kind in ("number", "integer"):
        return ui.input_numeric(id_, f.label, value, min=f.min, max=f.max, step=f.step or (1 if f.kind == "integer"
                                                                                           else None))
    if f.kind == "checkbox":
        return ui.input_checkbox(id_, f.label, bool(value))
    if f.kind == "select":
        return ui.input_select(id_, f.label, choices=dict(f.choices), selected=value)
    if f.kind == "radio":
        return ui.input_radio_buttons(id_, f.label, choices=dict(f.choices), selected=value, inline=True)
    return ui.input_text(id_, f.label, "" if value is None else str(value))


def update_field(f: T.Field, value):
    id_ = f"th_field_{f.key}"
    value = f.default if value is None else value
    if f.kind in ("number", "integer"):
        ui.update_numeric(id_, value=value)
    elif f.kind == "checkbox":
        ui.update_checkbox(id_, value=bool(value))
    elif f.kind == "select":
        ui.update_select(id_, selected=value)
    elif f.kind == "radio":
        ui.update_radio_buttons(id_, selected=value)
    else:
        ui.update_text(id_, value="" if value is None else str(value))


class Texts:
    """``t(key, **values)`` of the app, with the currency of the country."""

    def __init__(self, t, currency: str):
        self._t, self.currency = t, currency

    def __call__(self, key, /, **values):
        return self._t(key, **values)


def panel(country, language: str, t, catalog=None, simulator: bool = False) -> Panel:
    """The tab of ``country`` (which implements the contract); ``t``: texts of the app; ``catalog``: catalog of the
    app (labels of the parameter fields; default: :func:`~openfisca_policy_app.shiny.texts.interface_texts`).
    ``simulator`` (0.18): composition form open from the start and custom case selected (individual simulator)."""
    from openfisca_policy_app.shiny.texts import interface_texts

    catalog = catalog or interface_texts(country)
    t = Texts(t, country.currency)
    editable = reform_fields(country, language, catalog)
    defaults = country.default_options()
    fields = tuple(country.typical_household_fields(language))
    households = country.typical_households(defaults, language)
    first = next(iter(households.values()))
    axis = T.wage_axis(country, defaults, language)
    readings = T.readings(country, language)
    readings = {k: (t("typical.reading.ceq") if v == "ceq" else v) for k, v in readings.items()}
    variants = {v: t(f"variant.{v}") for v in country.variants}
    maximum = axis.default_max
    top = round(T.wage_grid(axis.base, maximum)[-1])
    choices = {k: h.label for k, h in households.items()} | {CUSTOM: t("typical.custom")}
    max_label = (t("typical.max", reference=axis.reference_label or "") if axis.reference
                 else t("typical.max_amount", unit=axis.unit))
    modes = {"amounts": t("typical.mode.amounts", currency=country.currency), "rates": t("typical.mode.rates")}
    abscissas = {"wage": axis.label, "start": t("typical.abscissa.start")}

    def control(widget, show=True):
        return widget if show else ui.div(widget, class_="d-none")

    composition = ui.layout_column_wrap(
        ui.input_numeric("th_wage", f"{axis.label} ({axis.unit})", round(first.wage, 3), min=0, step=10),
        *[field_input(f, first.values.get(f.key)) for f in fields], width="240px", fill=False)
    nav = ui.nav_panel(t("typical.tab"), ui.div(
        ui.card(
            ui.div(
                control(ui.input_select("th_variant", t("input.variant"), choices=variants, selected=defaults.variant,
                                        width="240px"), len(variants) > 1),
                ui.input_select("th_case", t("typical.case"), choices=choices,
                                selected=CUSTOM if simulator else next(iter(households)), width="260px"),
                ui.tags.button(t("typical.composition"), type="button", class_="btn btn-sm btn-outline-secondary",
                               **{"data-bs-toggle": "collapse", "data-bs-target": "#th_composition",
                                  "aria-expanded": "true" if simulator else "false",
                                  "aria-controls": "th_composition"}),
                *([ui.tags.button(t("typical.reform"), type="button", class_="btn btn-sm btn-outline-secondary",
                                  **{"data-bs-toggle": "collapse", "data-bs-target": "#th_reform",
                                     "aria-expanded": "false", "aria-controls": "th_reform"})] if editable else []),
                control(ui.input_radio_buttons("th_reading", t("typical.reading"), choices=readings,
                                               selected=next(iter(readings)), inline=True), len(readings) > 1),
                ui.div(ui.input_select("th_from", t("typical.from"), choices={}, width="180px"),
                       ui.input_select("th_to", t("typical.to"), choices={}, width="180px"),
                       class_="d-flex align-items-center column-gap-3 th-segment"),
                class_="d-flex flex-wrap column-gap-3 row-gap-2 align-items-end th-bar"),
            ui.div(ui.div(composition, class_="th-composition"), id="th_composition",
                   class_="collapse show" if simulator else "collapse"),
            *([ui.div(ui.div(
                ui.p(t("typical.reform_note", year=country.year(defaults)), class_="small text-muted mb-1"),
                scenario.parameter_editor(editable, country.parameter_sections, t, language, PREFIX),
                ui.div(ui.input_action_button("th_reform_apply", t("typical.reform_apply"),
                                              class_="btn-sm btn-primary"),
                       ui.input_action_button("th_reform_reset", t("button.reset"),
                                              class_="btn-sm btn-outline-secondary"),
                       class_="d-flex gap-2 mt-2"),
                class_="th-composition"), id="th_reform", class_="collapse")] if editable else []),
            ui.output_ui("th_reform_status"),
            *([ui.output_ui("th_difference_box")] if editable else []),
            ui.div(ui.output_ui("th_pills"), ui.output_ui("th_summary", class_="ms-auto"),
                   class_="d-flex flex-wrap align-items-center column-gap-3 th-incomes"),
            fill=False, class_="mb-2 th-config"),
        ui.layout_columns(
            ui.card(figures.output_figure("th_waterfall"),
                    ui.div(ui.input_action_button("th_fold", t("typical.fold_all"),
                                                  class_="btn-sm btn-outline-secondary"),
                           ui.span(" " + t("typical.fold_help"), class_="small text-muted")),
                    full_screen=True, fill=False),
            ui.card(
                ui.div(ui.input_slider("th_cursor", f"{axis.label} ({axis.unit})", min=0, max=top,
                                       value=min(round(first.wage), top), step=1, width="100%",
                                       # thousands separator of the language (audit F-15: « 4,600 » in French)
                                       sep=SEPARATORS.get(language, SEPARATORS[DEFAULT_LANGUAGE])[0]),
                       class_="th-cursor"),        # track aligned on the wage axis (www/typical_households.js)
                ui.div(id="th_status", class_="small text-muted",
                       **{"data-hover": t("typical.status.hover"), "data-frozen": t("typical.status.frozen")}),
                figures.output_figure("th_side"),
                ui.div(ui.input_radio_buttons("th_mode", None, choices=modes, selected="amounts", inline=True),
                       ui.input_numeric("th_max", max_label, maximum, min=T.MIN_MAX, max=T.MAX_MAX, step=1,
                                        width="220px"),
                       class_="d-flex flex-wrap column-gap-4 align-items-end"),
                full_screen=True, fill=False),
            col_widths={"sm": (12, 12), "xl": (6, 6)}, fill=False),
        ui.layout_columns(
            ui.card(ui.output_data_frame("th_table"), ui.output_ui("th_notes")),
            ui.card(figures.output_figure("th_rates"), ui.output_ui("th_rates_note"),
                    ui.input_radio_buttons("th_abscissa", t("typical.abscissa"), choices=abscissas, selected="wage",
                                           inline=True),
                    ui.p(t("typical.rates_help"), class_="small text-muted mb-0"),
                    full_screen=True, fill=False),
            col_widths={"sm": (12, 12), "xl": (6, 6)}, fill=False),
        ui.tags.style(CSS), ui.include_js(JS, method="inline")))

    def server(input, output, session):
        server_function(input, output, session, country, language, t, fields, editable, catalog)

    return Panel(nav=nav, server=server)


def server_function(input, output, session, country, language, t, fields, editable=(),  # noqa: C901
                    catalog=None):
    figure_texts = {"y_amount": t("typical.y_amount", currency=country.currency), "y_share": t("typical.y_share"),
                    "net": t("typical.net"), "average": t("typical.average"), "marginal": t("typical.marginal"),
                    "rates_title": t("typical.rates_title", start="{start}", end="{end}")}
    hints = {"fold": t("typical.hint.fold"), "unfold": t("typical.hint.unfold"), "imputed": t("typical.hint.imputed")}
    grids: dict = {}                        # (variant, reading, household key, maximum) -> cascades
    unfolded = reactive.value(frozenset())
    token = reactive.value(0)
    sent: dict = {}

    @reactive.calc
    def options():
        return dataclasses.replace(country.default_options(), variant=input.th_variant())

    @reactive.calc
    def households():
        return country.typical_households(options(), language)

    @reactive.calc
    def axis():
        return T.wage_axis(country, options(), language)

    @reactive.calc
    def maximum():
        return T.read_max(input.th_max(), axis().default_max)

    @reactive.calc
    def wages():
        return T.wage_grid(axis().base, maximum())

    @reactive.effect
    @reactive.event(input.th_case, input.th_variant)
    def _fill():
        h = households().get(input.th_case())
        if h is None:
            return
        ui.update_numeric("th_wage", value=round(h.wage, 3))
        for f in fields:
            update_field(f, h.values.get(f.key))

    def values():
        out = {}
        for f in fields:
            v = input[f"th_field_{f.key}"]()
            if v is None and f.kind in ("number", "integer"):
                return None
            out[f.key] = int(v) if f.kind == "integer" else v
        return out

    @reactive.calc
    def built():
        """Case of the fields without its wage (``(household, None)``), or ``(None, error)``."""
        v = values()
        if v is None:
            return None, None
        try:
            return country.typical_household(v, options()), None
        except ValueError as error:
            return None, str(error)

    @reactive.calc
    def case():
        h, _ = built()
        wage = input.th_wage()
        if h is None or wage is None:
            return None
        h = dataclasses.replace(h, wage=float(wage))
        named = households().get(input.th_case())
        if named is None:                   # custom case: its label may be a key of the country's catalog
            return dataclasses.replace(h, label=country.label(h.label, language))
        if named.key() == h.key():
            return dataclasses.replace(h, label=named.label)
        return dataclasses.replace(h, label=t("typical.custom_after", case=named.label))

    @reactive.calc
    def base_grid():
        """Grid of the case under the law in force."""
        h, _ = built()
        if h is None:
            return None
        h = dataclasses.replace(h, wage=0.0)
        w = wages()
        key = (input.th_variant(), input.th_reading(), h.key(), float(w[-1]))
        if key not in grids:
            if len(grids) > 16:
                grids.clear()
            grids[key] = T.grid_cascades(country, h, w, options(), input.th_reading(), language=language)
        return {"household": h, "wages": w, "cascades": grids[key]}

    @reactive.calc
    def difference():
        """Changes of the reform when the figures show reform − baseline (« difference » box), else None."""
        # the box exists once a reform is applied (reading a missing input would stop every figure silently)
        if not editable or "th_difference" not in input or not input.th_difference():
            return None
        changes = submitted()
        return changes or None

    @reactive.calc
    def grid():
        """Grid of the figures: the law in force, or reform − law in force (0.24)."""
        g, changes = base_grid(), difference()
        if g is None or changes is None:
            return g
        o = options()
        key = ("difference", o.variant, input.th_reading(), g["household"].key(), float(g["wages"][-1]),
               tuple(sorted(changes.items())))
        if key not in grids:
            if len(grids) > 16:
                grids.clear()
            try:
                reformed_grid = T.grid_cascades(country, g["household"], g["wages"], o, input.th_reading(),
                                                reform=reform_class(changes, country.year(o)), language=language)
            except Exception:  # noqa: BLE001 -- the status of the reform says why; figures stay on the baseline
                return g
            grids[key] = [T.difference(b, r) for b, r in zip(g["cascades"], reformed_grid, strict=True)]
        return {**g, "cascades": grids[key]}

    @reactive.calc
    def baseline_raw():
        """Cascade of the case under the law in force (folded)."""
        h, g = case(), base_grid()
        if h is None or g is None:
            return None
        i = T.grid_index(g["wages"], h.wage)
        return (g["cascades"][i] if i is not None
                else T.grid_cascades(country, h, [h.wage], options(), input.th_reading(), language=language)[0])

    @reactive.calc
    def computed():
        h, steps = case(), baseline_raw()
        if h is None or steps is None:
            return None
        if difference() is not None:
            r, _ = reform_raw()
            if r is not None:
                steps = T.difference(steps, r)
        return {"case": h, "steps": T.unfold(steps, unfolded()), "raw": steps}

    # Slider <-> wage field.
    @reactive.effect
    @reactive.event(input.th_cursor, ignore_init=True)
    def _cursor_to_wage():
        v = input.th_cursor()
        with reactive.isolate():
            s, w = input.th_wage(), wages()
        if v is None or (s is not None and s > w[-1] and v >= w[-1]):
            return
        i = T.nearest_index(w, v)
        # The slider snaps to whole steps: a wage off the grid (3 minimum wages…) keeps its value as long as the
        # cursor points at its nearest grid point.
        if s is not None and (abs(float(w[i]) - float(s)) < 0.5 or i == T.nearest_index(w, s)):
            return
        v = float(w[i])
        ui.update_numeric("th_wage", value=v)

    @reactive.effect
    @reactive.event(input.th_wage, input.th_variant, input.th_max)
    def _wage_to_cursor():
        s = input.th_wage()
        if s is None:
            return
        w = wages()
        top, step = int(w[-1]), float(w[1] - w[0])
        value = min(round(float(s)), top)
        with reactive.isolate():
            current = input.th_cursor()
        if current is not None and abs(float(current) - value) < 0.5 and sent.get("cursor") == (top, step):
            return
        sent["cursor"] = (top, step)
        ui.update_slider("th_cursor", value=value, max=top, step=step)

    @reactive.effect
    @reactive.event(input.th_slide)
    def _slide():
        x = input.th_slide()
        if x is None:
            return
        with reactive.isolate():
            s = input.th_wage()
        if s is None or abs(float(s) - x) >= 0.5:
            ui.update_slider("th_cursor", value=round(x))

    # Unfolding.
    @reactive.effect
    def _click():
        points = th_waterfall.clicked()
        if points is None or len(points) == 0 or "customdata" not in points:
            return
        try:
            drawn, i = (int(x) for x in str(points["customdata"].iloc[0]).split("|"))
        except ValueError:
            return
        with reactive.isolate():
            c = computed()
            if drawn != token() or c is None:
                return
            shown = [s for s, _ in T.displayed_steps(figure_steps(c), always(), hidden())]
            if i < len(shown):
                unfolded.set(frozenset(T.toggle(unfolded(), shown[i])))

    @reactive.effect
    @reactive.event(input.th_fold, input.th_reading, ignore_init=True)
    def _fold_all():
        unfolded.set(frozenset())

    @reactive.effect
    def _double_click():
        th_waterfall.double_clicked()
        with reactive.isolate():
            if unfolded():
                unfolded.set(frozenset())

    # Segment « From » → « To ».
    @reactive.calc
    def side_cascades():
        g = grid()
        return None if g is None else [T.unfold(c, unfolded()) for c in g["cascades"]]

    @reactive.calc
    def all_concepts():
        c = side_cascades()
        return T.concepts_of(c[0]) if c else []

    segment_value = reactive.value(None)

    @reactive.effect
    def _segment():
        s = T.read_segment(all_concepts(), input.th_from(), input.th_to())
        with reactive.isolate():
            if segment_value() != s:
                segment_value.set(s)

    def segment():
        # The value is set by an effect, after the renders that read it: when the reading or the unfolding
        # changes, it may still name incomes of the previous cascade. Re-read it against the current one.
        return T.current_segment(all_concepts(), segment_value())

    @reactive.effect
    def _segment_choices():
        concepts, s = all_concepts(), segment()
        if s is None:
            return
        with reactive.isolate():
            if sent.get("segment") == (tuple(concepts), s):
                return
            sent["segment"] = (tuple(concepts), s)
        start, end = T.segment_choices(concepts, s)
        ui.update_select("th_from", choices={n: T.short_name(n) for n in start}, selected=s[0])
        ui.update_select("th_to", choices={n: T.short_name(n) for n in end}, selected=s[1])

    def cut(steps):
        part = T.truncate(steps, segment())
        return steps if part is None else part

    def figure_steps(c):
        return cut(c["steps"])

    @reactive.calc
    def segment_cascades():
        return [cut(c) for c in side_cascades() or []]

    @reactive.calc
    def range_cascades():
        g = grid()
        if g is None:
            return []
        return [[T.unfold(c, u) for c in g["cascades"]] for u in ((), T.ALL)]

    @reactive.calc
    def bounds():
        g = grid()
        if g is None:
            return None
        s = segment()
        groups = [[T.truncate(c, s) for c in group] for group in range_cascades()] + [segment_cascades()]
        low, high = T.bounds_per_point(groups, len(g["wages"]))
        return g["wages"], low, high

    @reactive.calc
    def current_range():
        c, b = computed(), bounds()
        if c is None or b is None:
            return None
        return T.range_at_wage(b[0], b[1], b[2], axis().base, c["case"].wage, [figure_steps(c)])

    @reactive.calc
    def always():
        return T.displayed_labels(segment_cascades())

    hidden_value = reactive.value(frozenset())

    @reactive.effect
    @reactive.event(input.th_hidden)
    def _hidden():
        new = frozenset(input.th_hidden() or ())
        if new != hidden_value():
            hidden_value.set(new)

    def hidden() -> frozenset:
        return hidden_value() - frozenset(segment() or ())

    @reactive.calc
    def colors() -> dict:
        r = range_cascades()
        concepts = T.concepts_of(r[-1][-1]) if r and r[-1] else []
        return T.concept_colors(concepts) | T.instrument_colors(side_cascades() or [])

    @reactive.effect
    async def _send_grid():
        g, cascades, b = grid(), side_cascades(), bounds()
        if g is None or cascades is None or b is None:
            return
        message = T.browser_grid(g["wages"], segment_cascades(), always=always(), colors=colors(), hidden=hidden(),
                                 hints=hints, number=lambda x: format_number(x, language, 0))
        if message is not None:
            message["ranges"] = T.ranges_per_point(b[0], b[1], b[2], axis().base)
            message["line"] = line(0.0)
            # abscissa of the line of the rates figure at each point (the wage, or the starting income)
            r = rate_series()
            message["rates_x"] = (message["wages"] if input.th_abscissa() == "wage" or r is None
                                  else [float(v) for v in r[0]])
        await session.send_custom_message("th_grid", message)

    @render.ui
    def th_pills():
        cascades = side_cascades()
        if not cascades:
            return None
        palette, masked, concepts = colors(), hidden(), all_concepts()
        s = segment() or (concepts[0], concepts[-1])
        i, j = concepts.index(s[0]), concepts.index(s[1])

        def pill(k, n):
            outside, bound = not i <= k <= j, k in (i, j)
            css = "th-pill" + (" masked" if n in masked else "") + (" outside" if outside else "")
            title = (t("typical.out_of_segment", income=n) if outside else t("typical.segment_bound", income=n)
                     if bound else n)
            attrs = {"data-name": n, "aria-pressed": "false" if n in masked or outside else "true"}
            if outside or bound:
                attrs["disabled"] = "disabled"
            return ui.tags.button(ui.span(class_="th-dot", style=f"background:{palette.get(n, T.CONCEPT_COLOR)}"),
                                  T.short_name(n), type="button", class_=css, title=title, **attrs)

        return ui.div(ui.span(t("typical.incomes"), class_="small text-muted me-1", title=t("typical.incomes_help")),
                      *[pill(k, n) for k, n in enumerate(concepts)],
                      class_="d-flex flex-wrap align-items-center gap-1", id="th_pills_list")

    @render.ui
    def th_summary():
        c = computed()
        if c is None:
            _, error = built()
            text = t("typical.invalid", error=error) if error else t("typical.incomplete")
            return ui.p(text, class_="text-muted small")
        o = options()
        return ui.p(ui.strong(c["case"].label), " — ",
                    t("typical.summary", year=country.year(o), variant=t(f"variant.{o.variant}")),
                    class_="small text-muted mb-0")

    def waterfall_title(c) -> str:
        readings = {k: (t("typical.reading.ceq") if v == "ceq" else v)
                    for k, v in T.readings(country, language).items()}
        title = t("typical.waterfall_title", reading=readings.get(input.th_reading(), ""), case=c["case"].label)
        return title + t("typical.difference_suffix") if difference() is not None else title

    structure = reactive.value(None)

    @reactive.effect
    def _structure():
        c = computed()
        if c is None:
            new = None
        else:
            v = T.waterfall_values(figure_steps(c), 0, always(), colors(), hidden(), hints)
            new = (tuple(v["x"]), tuple(v["measure"]), tuple(v["colors"]), tuple(v["patterns"]))
        with reactive.isolate():
            if structure() != new:
                structure.set(new)

    @figures.render_figure
    def th_waterfall():
        if structure() is None:
            return None
        with reactive.isolate():
            c, r, keep = computed(), current_range(), always()
            if c is None:
                return None
            n = token() + 1
            token.set(n)
            return figures.widget(waterfall_figure(figure_steps(c), waterfall_title(c), n, r, keep, colors(),
                                                   hidden(), language, figure_texts["y_amount"], hints))

    @reactive.effect
    def _waterfall_values():
        c, r = computed(), current_range()
        widget = th_waterfall.widget
        if c is None or widget is None or not widget.data:
            return
        with reactive.isolate():
            n = token() + 1
        v = T.waterfall_values(figure_steps(c), n, always(), colors(), hidden(), hints,
                               lambda x: format_number(x, language, 0))
        trace = widget.data[0]
        if list(trace.x) != v["x"] or list(trace.marker.color) != v["colors"]:
            return
        with reactive.isolate():
            token.set(n)
        with widget.batch_update():
            trace.y, trace.base, trace.text = v["y"], v["base"], v["text"]
            trace.customdata, trace.hovertext = v["customdata"], v["hovertext"]
            widget.layout.title.text = waterfall_title(c)
            if r is not None:
                widget.layout.yaxis.range = r

    def side_title() -> str:
        title = t("typical.side_title", axis=axis().label)
        return title + t("typical.difference_suffix") if difference() is not None else title

    @figures.render_figure
    def th_side():
        g = grid()
        if g is None:
            return None
        mode = "amounts" if difference() is not None else input.th_mode()  # shares of a difference: no
        with reactive.isolate():
            s = input.th_wage()
        return figures.widget(side_figure(g["wages"], segment_cascades(), mode, axis(), s,
                                          side_title(), maximum(), colors(), hidden(),
                                          language, figure_texts))

    @reactive.effect
    def _line():
        s = input.th_wage()
        widget = th_side.widget
        if widget is None or s is None:
            return
        with widget.batch_update():
            widget.layout.shapes = [line(float(s))]

    def rate_series():
        # rates of the law in force, also when the figures show the difference (rates of differences mean nothing)
        g, s = base_grid(), segment()
        if g is None or s is None:
            return None
        cascades = [T.unfold(c, unfolded()) for c in g["cascades"]]
        concepts, _ = T.curves_and_areas(cascades)
        end = T.rate_target(cascades[0], s)
        if s[0] not in concepts or end not in concepts:
            return None
        return concepts[s[0]], concepts[end], s[0], end, end != s[1]

    def rate_x(s):
        g, r = grid(), rate_series()
        if s is None or g is None or r is None:
            return None
        if input.th_abscissa() == "wage":
            return float(s)
        return float(np.interp(float(s), np.asarray(g["wages"], dtype=float), r[0]))

    @figures.render_figure
    def th_rates():
        g, r = grid(), rate_series()
        if g is None or r is None:
            return None
        with reactive.isolate():
            x = rate_x(input.th_wage())
        return figures.widget(rates_figure(g["wages"], r[0], r[1], r[2], r[3], input.th_abscissa(), axis(), x,
                                           maximum(), language, figure_texts, side_right_margin(input.th_mode())))

    @reactive.effect
    def _rates_line():
        x = rate_x(input.th_wage())
        widget = th_rates.widget
        if widget is None or x is None:
            return
        with widget.batch_update():
            widget.layout.shapes = [line(x)]

    @render.ui
    def th_rates_note():
        r = rate_series()
        if r is None or not r[4]:
            return None
        return ui.p(t("typical.rates_capped", end=T.short_name(r[3])), class_="small text-warning mb-0")

    # Reform: parameters edited in the tab, the case computed under the law in force and under the reform.
    submitted = reactive.value({})
    reform_errors = reactive.value([])
    reformed: dict = {}                     # (variant, reading, household key, wage, changes) -> cascade

    @reactive.effect
    @reactive.event(input.th_reform_apply)
    def _reform_apply():
        year = country.year(country.default_options())
        changes, messages = params.read_changes(list(editable), {f.id: input[PREFIX + f.id]() for f in editable},
                                                country.reference_system(), year, language, catalog)
        reform_errors.set(messages)
        if not messages:
            submitted.set(changes)

    @reactive.effect
    @reactive.event(input.th_reform_reset)
    def _reform_reset():
        scenario.reset_parameters(editable, PREFIX)
        reform_errors.set([])
        submitted.set({})

    @reactive.calc
    def reform_raw():
        """``(folded cascade of the case under the reform, error)``; ``(None, None)`` without reform."""
        changes, h = submitted(), case()
        if not changes or h is None:
            return None, None
        o = options()
        key = (o.variant, input.th_reading(), h.key(), float(h.wage), tuple(sorted(changes.items())))
        if key not in reformed:
            if len(reformed) > 16:
                reformed.clear()
            try:
                reformed[key] = T.grid_cascades(country, h, [h.wage], o, input.th_reading(),
                                                reform=reform_class(changes, country.year(o)), language=language)[0]
            except Exception as error:  # noqa: BLE001 -- shown to the user
                return None, str(error)
        return reformed[key], None

    @reactive.calc
    def reform_steps():
        """``(unfolded steps under the reform, error)``; ``(None, None)`` without reform."""
        r, error = reform_raw()
        return (None, error) if r is None else (T.unfold(r, unfolded()), None)

    @reactive.calc
    def reform_active() -> bool:
        return bool(submitted()) and reform_raw()[0] is not None

    @render.ui
    def th_difference_box():
        if not reform_active():
            return None
        with reactive.isolate():
            value = "th_difference" in input and bool(input.th_difference())
        return ui.div(ui.input_checkbox("th_difference", t("typical.difference"), value),
                      ui.span(t("typical.difference_help"), class_="small text-muted"),
                      class_="d-flex flex-wrap align-items-center column-gap-2 th-difference")

    @render.ui
    def th_reform_status():
        messages, changes = reform_errors(), submitted()
        if messages:
            return ui.div(ui.strong(t("text.errors")), ui.tags.ul(*[ui.tags.li(m) for m in messages]),
                          class_="alert alert-danger small mb-0")
        if not changes:
            return None
        _, error = reform_steps()
        if error:
            return ui.p(t("typical.reform_failed", error=error), class_="small text-danger mb-0")
        lines = [ui.tags.li(x) for x in display.change_lines(changes, list(editable), language)]
        return ui.div(ui.strong(t("typical.reform_active", count=len(changes))), ui.tags.ul(*lines, class_="mb-0"),
                      class_="small")

    @render.data_frame
    def th_table():
        b = baseline_raw()
        if b is None:
            return render.DataGrid(pd.DataFrame())
        b = T.unfold(b, unfolded())
        r, _ = reform_steps()
        table = steps_table(b, t) if r is None else comparison_table(b, r, t)
        return render.DataGrid(table, filters=False, width="100%", height="auto", summary=False)

    @render.ui
    def th_notes():
        c = computed()
        if c is None:
            return None
        methods = sorted({str(s["imputed"]) for s in c["steps"] if s.get("imputed")})
        notes = []
        if methods:
            notes.append(ui.p(t("typical.notes.imputed", methods=" ; ".join(methods)), class_="small"))
        for w in country.warnings(options(), language):
            notes.append(ui.p(w, class_="small text-warning"))
        a = axis()
        top = (f"{format_number(maximum(), language, 0)} {a.reference_label or ''}".strip() if a.reference
               else f"{format_number(wages()[-1], language, 0)} {a.unit}")
        notes.append(ui.p(t("typical.notes.generic", year=country.year(options()), points=T.N_POINTS, maximum=top),
                          class_="small text-muted"))
        return ui.div(*notes)
