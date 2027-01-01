"""Baseline / reform simulation of a country and its result, ready to display or export.

Safeguard kept from ``ceq_tunisie.moteur``: without any change only the ``baseline`` simulation is built
and the reform is equal to it by construction.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

import pandas as pd

from openfisca_policy_app.engine import disclosure, statistics
from openfisca_policy_app.engine.cache import cache_key
from openfisca_policy_app.engine.country import BASELINE, REFORM, Country, Options
from openfisca_policy_app.engine.provenance import provenance, reproduction_script
from openfisca_policy_app.engine.reform import reform_class


@dataclass
class Result:
    country: Country = field(repr=False)
    options: Options
    changes: dict[str, float]
    period: str
    aggregates_baseline: dict[str, float]
    aggregates_reform: dict[str, float]
    stats_baseline: dict
    stats_reform: dict
    cache_key: str
    duration: float = 0.0
    n_households: int = 0
    #: Registry name, dataset fingerprint and versions (:func:`openfisca_policy_app.engine.provenance.provenance`).
    provenance: dict = field(default_factory=dict)
    #: Incidence, progressivity, winners and losers (:meth:`Country.extended_statistics`); ``{}`` if none.
    extended: dict = field(default_factory=dict)
    #: Sample and population represented (:meth:`Country.sample`), shown by the « Data » page; ``{}`` if unknown.
    sample: dict = field(default_factory=dict)
    #: Disclosure control (LAB-12, :mod:`openfisca_policy_app.engine.disclosure`): threshold in households and number
    #: of masked cells.
    disclosure: dict = field(default_factory=dict)
    #: Published figures against simulated ones, with the pass-through coefficient (:meth:`Country.revenue_targets`),
    #: shown by the « Data » page, never applied; ``[]`` if the country declares no target.
    revenue_targets: list = field(default_factory=list)

    @property
    def unchanged(self) -> bool:
        return not self.changes

    def aggregates_table(self, language: str | None = None, scale: float = 1e6) -> pd.DataFrame:
        """Baseline / reform / delta of each aggregate (in millions of currency per year by default)."""
        c = self.country
        unit = c.label("unit.millions", language, currency=c.currency)
        baseline, reform = c.label("column.baseline", language), c.label("column.reform", language)
        delta = c.label("column.delta", language)
        rows = []
        for aggregate in c.aggregates:
            b = self.aggregates_baseline.get(aggregate.variable, float("nan"))
            r = self.aggregates_reform.get(aggregate.variable, float("nan"))
            rows.append({c.label("column.aggregate", language): c.label(aggregate.label, language),
                         f"{baseline} ({unit})": b / scale, f"{reform} ({unit})": r / scale,
                         f"{delta} ({unit})": (r - b) / scale,
                         c.label("column.delta_pct", language): 100.0 * (r - b) / b if b else float("nan")})
        return pd.DataFrame(rows)

    def inequality_table(self, language: str | None = None) -> pd.DataFrame:
        """Gini and poverty headcount by income concept, baseline and reform."""
        c = self.country
        sb, sr = self.stats_baseline["summary"], self.stats_reform["summary"]
        baseline, reform = c.label("column.baseline", language), c.label("column.reform", language)
        delta = c.label("column.delta", language)
        rows = []
        for concept in c.income_concepts:
            row = {c.label("column.concept", language): c.label(concept.label, language)}
            for column in ("gini", "headcount"):
                name = c.label(f"column.{column}", language)
                b, r = sb.loc[concept.variable, column], sr.loc[concept.variable, column]
                row.update({f"{name} ({baseline})": b, f"{name} ({reform})": r, f"{delta} {name}": r - b})
            rows.append(row)
        return pd.DataFrame(rows)

    def deciles_table(self, concept: str, language: str | None = None) -> pd.DataFrame:
        """Mean per-capita ``concept`` by decile, baseline and reform."""
        c = self.country
        b = self.stats_baseline["deciles"][concept]["mean_per_capita"]
        r = self.stats_reform["deciles"][concept]["mean_per_capita"]
        out = pd.DataFrame({c.label("column.baseline", language): b, c.label("column.reform", language): r})
        out[c.label("column.delta", language)] = r - b
        out.index.name = c.label("column.decile", language)
        return out.reset_index()

    def incidence_table(self, simulation_name: str = BASELINE, language: str | None = None) -> pd.DataFrame:
        """Net incidence by decile of the ranking concept, in % of its income (benefits > 0, taxes < 0)."""
        c = self.country
        if not self.extended:
            return pd.DataFrame()
        table = self.extended["incidence"][simulation_name]
        labels = {a.variable: c.label(a.label, language) for a in c.aggregates}
        out = table.rename(columns=labels)
        out.index.name = c.label("column.decile", language)
        return out.reset_index()

    def progressivity_table(self, language: str | None = None) -> pd.DataFrame:
        """Concentration coefficient and Kakwani index of each instrument, baseline and reform."""
        c = self.country
        if not self.extended:
            return pd.DataFrame()
        table = self.extended["progressivity"]
        baseline, reform = c.label("column.baseline", language), c.label("column.reform", language)
        labels = {a.variable: c.label(a.label, language) for a in c.aggregates}
        out = pd.DataFrame({
            c.label("column.instrument", language): [labels.get(v, v) for v in table.index],
            f"{c.label('column.kakwani', language)} ({baseline})": table["kakwani_baseline"].to_numpy(),
            f"{c.label('column.kakwani', language)} ({reform})": table["kakwani_reform"].to_numpy(),
        })
        return out

    def winners_table(self, language: str | None = None) -> pd.DataFrame:
        """Share of winners, losers and unchanged people, and mean change per capita, by decile."""
        c = self.country
        if not self.extended:
            return pd.DataFrame()
        table = self.extended["winners"]
        out = table.rename(columns={k: c.label(f"column.{k}", language, currency=c.currency) for k in table.columns})
        out.index.name = c.label("column.decile", language)
        return out.reset_index()

    def to_dict(self) -> dict:
        """Machine-readable export (variable names, no label, no rounding)."""
        return {"country": self.country.code, "cache_key": self.cache_key, "options": self.options.to_dict(),
                "changes": self.changes, "period": self.period, "n_households": self.n_households,
                "provenance": self.provenance, "sample": self.sample, "disclosure": self.disclosure,
                "revenue_targets": self.revenue_targets,
                "aggregates": {"baseline": self.aggregates_baseline, "reform": self.aggregates_reform},
                "statistics": {"baseline": statistics.to_records(self.stats_baseline),
                               "reform": statistics.to_records(self.stats_reform),
                               "extended": statistics.extended_to_records(self.extended)}}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=1, sort_keys=True, default=float)

    def reproduction_script(self) -> str:
        """Python script that recomputes this result and checks it (:mod:`openfisca_policy_app.engine.provenance`)."""
        return reproduction_script(self)


def simulate(country: Country, options: Options | None = None, changes: dict[str, float] | None = None,
             extra_variables=()) -> Result:
    """Simulate ``options`` of ``country`` with ``changes`` (``path -> value``, model units).

    Changes are expected to have been validated (:func:`openfisca_policy_app.engine.validate`).
    ``extra_variables``: aggregates computed in addition to ``country.aggregates``."""
    options = options or country.default_options()
    changes = dict(changes or {})
    t0 = time.time()
    scenario = country.build_scenario(options, reform_class(changes, country.year(options)))
    variables = list(dict.fromkeys([a.variable for a in country.aggregates] + list(extra_variables)))

    def compute(name):
        return ({v: country.aggregate(scenario, v, name) for v in variables}, country.statistics(scenario, name))

    aggregates_baseline, stats_baseline = compute(BASELINE)
    if changes:
        if REFORM not in scenario.simulations:
            raise RuntimeError(f"{type(country).__name__}.build_scenario: no 'reform' simulation for changes")
        aggregates_reform, stats_reform = compute(REFORM)
    else:
        aggregates_reform, stats_reform = dict(aggregates_baseline), stats_baseline
    result = Result(country=country, options=options, changes=changes, period=str(scenario.period),
                    aggregates_baseline=aggregates_baseline, aggregates_reform=aggregates_reform,
                    stats_baseline=stats_baseline, stats_reform=stats_reform,
                    cache_key=cache_key(country.cache_content(options, changes)), duration=time.time() - t0,
                    n_households=country.number_of_households(scenario),
                    provenance=provenance(country, options, scenario),
                    extended=country.extended_statistics(scenario), sample=country.sample(scenario),
                    revenue_targets=country.revenue_targets(scenario, options))
    disclosure.apply(result, disclosure.min_cell_size(country))
    return result
