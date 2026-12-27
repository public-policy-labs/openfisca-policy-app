"""Display tables of a result: numbers formatted by language (pure functions, tested without Shiny).

Amounts in millions with one decimal, percentages in %, Gini with three decimals, deltas signed; a missing
value (no poverty line) reads ``—``. Exports (:meth:`Result.to_json`) keep the raw numbers.
"""

from __future__ import annotations

import pandas as pd

from openfisca_policy_app.engine.formatting import DEFAULT_LANGUAGE, SEPARATORS, format_number, format_percent


def aggregates(result, language: str | None = None, reform: bool = True) -> pd.DataFrame:
    """Aggregate, baseline (and reform, delta, delta %) as text."""
    table = result.aggregates_table(language)
    columns = list(table.columns)
    out = pd.DataFrame({columns[0]: table[columns[0]]})
    out[columns[1]] = [format_number(v, language, 1) for v in table[columns[1]]]
    if reform:
        out[columns[2]] = [format_number(v, language, 1) for v in table[columns[2]]]
        out[columns[3]] = [format_number(v, language, 1, sign=True) for v in table[columns[3]]]
        out[columns[4]] = [format_percent(v / 100, language, 2, sign=True) for v in table[columns[4]]]
    return out


def inequality(result, language: str | None = None, reform: bool = True) -> pd.DataFrame:
    """Gini and poverty headcount by concept (baseline, reform, delta) as text; headcount in %."""
    table = result.inequality_table(language)
    columns = list(table.columns)        # concept, gini b / r / delta, headcount b / r / delta
    kept = [0, 1, 2, 3, 4, 5, 6] if reform else [0, 1, 4]
    out = pd.DataFrame({columns[0]: table[columns[0]]})
    for index in kept[1:]:
        delta = index in (3, 6)
        if index <= 3:
            values = [format_number(v, language, 4 if delta else 3, sign=delta) for v in table[columns[index]]]
        else:
            values = [format_percent(v, language, 1, sign=delta) for v in table[columns[index]]]
        out[columns[index]] = values
    return out


def change_lines(changes: dict[str, float], fields, language: str | None = None) -> list[str]:
    """``label : before → after`` of each change, in the displayed unit (percent for rates); a path without
    field is shown as is."""
    by_path = {f.path: f for f in fields}
    lines = []
    for path, value in changes.items():
        field = by_path.get(path)
        if field is None:
            lines.append(f"{path} = {_short(value, language)}")
            continue
        after = value * 100 if field.percent else value
        colon = "\u00a0:" if (language or "fr") == "fr" else ":"
        lines.append(f"{field.label}{colon} {_short(field.displayed, language)} → {_short(after, language)}")
    return lines


def _short(value: float, language: str | None) -> str:
    """Up to 6 decimals, trailing zeros removed."""
    text = format_number(value, language, 6)
    decimal = SEPARATORS.get(language or DEFAULT_LANGUAGE, SEPARATORS[DEFAULT_LANGUAGE])[1]
    if decimal in text:
        text = text.rstrip("0").rstrip(decimal)
    return text


def incidence(result, simulation_name: str = "baseline", language: str | None = None) -> pd.DataFrame:
    """Net incidence by decile (% of the ranking income), signed, two decimals."""
    table = result.incidence_table(simulation_name, language)
    if table.empty:
        return table
    out = table[[table.columns[0]]].copy()
    for column in table.columns[1:]:
        out[column] = [format_number(v, language, 2, sign=True) for v in table[column]]
    return out


def winners(result, language: str | None = None) -> pd.DataFrame:
    """Shares of winners / losers / unchanged (one decimal) and mean change per capita (signed, no decimal)."""
    table = result.winners_table(language)
    if table.empty:
        return table
    out = table[[table.columns[0]]].copy()
    for column in table.columns[1:-1]:
        out[column] = [format_number(v, language, 1) for v in table[column]]
    out[table.columns[-1]] = [format_number(v, language, 0, sign=True) for v in table[table.columns[-1]]]
    return out


def progressivity(result, language: str | None = None) -> pd.DataFrame:
    """Kakwani index of each instrument, baseline and reform (four decimals)."""
    table = result.progressivity_table(language)
    if table.empty:
        return table
    out = table[[table.columns[0]]].copy()
    for column in table.columns[1:]:
        out[column] = [format_number(v, language, 4) for v in table[column]]
    return out
