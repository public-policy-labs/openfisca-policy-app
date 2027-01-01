"""« Data » page (LAB-14): the identity card of the dataset (:func:`openfisca_policy_app.engine.data_sheet`).

Pure functions (``rows`` and ``chain_rows`` return text, tested without a browser) and one renderer, :func:`page`.
"""

from __future__ import annotations

from shiny import ui

from openfisca_policy_app.engine.formatting import format_number

SAMPLE_KEYS = ("households", "people", "households_represented", "people_represented")


def _format(value, language) -> str:
    if isinstance(value, bool) or value is None:
        return str(value) if value is not None else ""
    if isinstance(value, (int, float)):
        return format_number(value, language)
    return str(value)


def survey_rows(sheet: dict, t) -> list[tuple[str, str]]:
    survey = sheet["survey"]
    return [(t("data.survey"), str(survey["label"])), (t("about.survey_year"), str(survey["year"])),
            *[(str(k), str(v)) for k, v in survey["description"]]]


def chain_rows(sheet: dict, t, language: str | None = None) -> list[tuple[str, list[tuple[str, str]]]]:
    """``(step title, [(item label, text)])`` for each step of the chain."""
    out = []
    for step in sheet["chain"]:
        items = []
        for key, value in step["items"]:
            if step["step"] in ("source", "model"):
                items.append((str(key), str(value)))
            elif key.startswith("files:"):
                size = format_number(value["bytes"] / 1e6, language, 1)
                items.append((t("data.files", step=key.split(":", 1)[1]),
                              t("data.files_value", count=value["count"], size=size, names=", ".join(value["names"]))))
            else:
                items.append((t(f"data.{key}"), str(value)))
        out.append((t(f"step.{step['step']}"), items))
    return out


def sample_rows(sheet: dict, t, language: str | None = None) -> list[tuple[str, str]]:
    sample = sheet["sample"]
    return [(t(f"sample.{key}"), format_number(sample[key], language)) for key in SAMPLE_KEYS if key in sample]


def count_rows(sheet: dict, language: str | None = None) -> list[tuple[str, str]]:
    """Counts of the manifest, flattened one level (``table: rows``)."""
    out = []
    for key, value in sheet["counts"].items():
        if isinstance(value, dict):
            out.extend((f"{key} : {k}", _format(v, language)) for k, v in value.items())
        else:
            out.append((str(key), _format(value, language)))
    return out


def concept_rows(sheet: dict, label, t, currency: str, language: str | None = None) -> list[tuple[str, str, str]]:
    return [(label(c["label"]), c["variable"],
             t("data.no_line") if c["poverty_line"] is None
             else f"{format_number(c['poverty_line'], language)} {currency}")
            for c in sheet["concepts"]]


def revenue_rows(sheet: dict, t, currency: str, language: str | None = None) -> list[tuple[str, ...]]:
    """``(instrument, published year, simulated, published, coefficient, source)`` per published figure, amounts in
    billions of ``currency``; a year other than the simulated one is marked ``*``."""
    out = []
    for row in sheet.get("revenues") or ():
        year = "" if row["year"] is None else str(row["year"])
        if row["year"] is not None and row["year"] != row["simulated_year"]:
            year += " *"
        coefficient = row["coefficient"]
        out.append((str(row["label"]), year, format_number(row["simulated"] / 1e9, language, 1),
                    format_number(row["published"] / 1e9, language, 1),
                    "" if coefficient != coefficient else format_number(coefficient, language, 2),
                    str(row["source"])))
    return out


def _table(rows, header=None):
    head = [ui.tags.thead(ui.tags.tr(*[ui.tags.th(h) for h in header]))] if header else []
    return ui.tags.table(*head, ui.tags.tbody(*[ui.tags.tr(*[ui.tags.td(c) for c in row]) for row in rows]),
                         class_="table table-sm")


def page(sheet: dict, t, label, currency: str, language: str | None = None):
    """The « Data » page of ``sheet``."""
    parts = [ui.p(t("text.data_intro"), class_="text-muted"),
             ui.card(ui.card_header(t("heading.data_survey")), _table(survey_rows(sheet, t)))]
    steps = chain_rows(sheet, t, language)
    if steps:
        parts.append(ui.card(ui.card_header(t("heading.data_chain")),
                             *[ui.div(ui.h6(f"{i}. {title}"), _table(items)) for i, (title, items)
                               in enumerate(steps, 1)]))
    else:
        parts.append(ui.p(t("text.data_no_manifest"), class_="text-muted"))
    sample = sample_rows(sheet, t, language)
    if sample:
        parts.append(ui.card(ui.card_header(t("heading.data_sample")), _table(sample),
                             ui.p(t("text.data_sample"), class_="text-muted small")))
    counts = count_rows(sheet, language)
    if counts:
        note = ([ui.p(t("text.disclosure", n=sheet["min_cell_size"]), class_="text-muted small")]
                if sheet.get("min_cell_size") else [])
        parts.append(ui.card(ui.card_header(t("heading.data_counts")), _table(counts), *note))
    concepts = concept_rows(sheet, label, t, currency, language)
    if concepts:
        parts.append(ui.card(ui.card_header(t("heading.data_concepts")),
                             _table(concepts, (t("column.concept"), t("data.variable"), t("data.poverty_line")))))
    revenues = revenue_rows(sheet, t, currency, language)
    if revenues:
        simulated_year = sheet["revenues"][0]["simulated_year"]
        notes = [ui.p(t("text.data_revenues"), class_="text-muted small")]
        if any(row[1].endswith("*") for row in revenues):
            notes.append(ui.p(t("text.data_revenues_other_year", year=simulated_year), class_="text-muted small"))
        parts.append(ui.card(ui.card_header(t("heading.data_revenues")),
                             _table(revenues, (t("data.revenue_instrument"), t("data.revenue_year"),
                                               t("data.revenue_simulated", currency=currency),
                                               t("data.revenue_published", currency=currency),
                                               t("data.revenue_coefficient"), t("data.revenue_source"))),
                             *notes))
    return ui.div(*parts)
