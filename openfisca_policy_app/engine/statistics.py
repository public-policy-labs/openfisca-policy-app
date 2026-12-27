"""CEQ statistics of a simulation, on arrays (``openfisca_ceq.tools.statistics``).

Fixed schema, shared by every country:

- ``summary``: one row per income concept (index), columns ``mean_per_capita`` (person-weighted mean of
  the per-capita income), ``gini`` (person-weighted, on per-capita income) and ``headcount`` (share of
  people under the poverty line; ``nan`` without a line);
- ``deciles``: concept -> table indexed by decile (1 to 10, people ranked by per-capita income of that
  concept), columns ``mean_per_capita`` and ``population_share_pct``;
- ``counts`` (optional, LAB-12): unweighted numbers of households behind the cells, read by the disclosure control
  (:mod:`openfisca_policy_app.engine.disclosure`) and dropped by it: ``deciles`` (concept -> households by decile)
  and ``poor`` (concept -> households under the poverty line, absent without a line). Never exported.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd
from openfisca_ceq.tools import statistics as ceq

SUMMARY_COLUMNS = ("mean_per_capita", "gini", "headcount")
DECILE_COLUMNS = ("mean_per_capita", "population_share_pct")


def ceq_statistics(incomes: Mapping[str, object], household_weight, people,
                   poverty_lines: Mapping[str, float | None] | None = None) -> dict:
    """Statistics of household ``incomes`` (concept -> array) weighted by ``household_weight`` times
    ``people`` (persons per household)."""
    poverty_lines = poverty_lines or {}
    weights = ceq.person_weights(household_weight, people)
    rows, deciles, decile_counts, poor_counts = {}, {}, {}, {}
    for concept, values in incomes.items():
        per_capita = ceq.per_capita(values, people)
        line = poverty_lines.get(concept)
        rows[concept] = {
            "mean_per_capita": ceq.weighted_mean(per_capita, weights),
            "gini": ceq.gini(per_capita, weights),
            "headcount": float("nan") if line is None else ceq.headcount(per_capita, line, weights),
        }
        if line is not None:
            poor_counts[concept] = int((np.asarray(per_capita) < line).sum())
        labels = ceq.decile_labels(per_capita, weights)
        table = ceq.decile_table(per_capita, labels, weights)
        deciles[concept] = table.rename(columns={"mean": "mean_per_capita"})[list(DECILE_COLUMNS)]
        decile_counts[concept] = pd.Series(labels).value_counts().reindex(table.index, fill_value=0)
    summary = pd.DataFrame.from_dict(rows, orient="index", columns=list(SUMMARY_COLUMNS))
    summary.index.name = "concept"
    return {"summary": summary, "deciles": deciles, "counts": {"deciles": decile_counts, "poor": poor_counts}}


def to_records(stats: dict) -> dict:
    """JSON-ready form of :func:`ceq_statistics` output (no rounding; ``nan`` kept as ``NaN``)."""
    return {
        "summary": stats["summary"].reset_index().to_dict(orient="records"),
        "deciles": {concept: table.reset_index().to_dict(orient="records")
                    for concept, table in stats["deciles"].items()},
    }


INCIDENCE_GROUPS = ("direct_taxes", "contributions", "indirect_taxes", "direct_transfers", "indirect_subsidies",
                    "in_kind")
WINNERS_COLUMNS = ("winners_pct", "gain_over_5_pct", "losers_pct", "loss_over_5_pct", "unchanged_pct",
                   "mean_change_per_capita")
#: Relative change (share of the baseline welfare per capita) above which a winner or loser counts among those who gain
#: or lose "more than 5 %" (PolicyEngine's ``IntraDecileImpact`` split, LAB-16 / B2).
LARGE_CHANGE = 0.05
#: Disjoint groups of households by change, whose unweighted counts feed the disclosure control (LAB-12).
CHANGE_GROUPS = ("gain_over_5", "gain_under_5", "unchanged", "loss_under_5", "loss_over_5")


def extended_statistics(rank_income, instruments: Mapping[str, tuple[int, object, object]], welfare_baseline,
                        welfare_reform, incomes: Mapping[str, object], household_weight, people,
                        tolerance: float = 1.0) -> dict:
    """Incidence, progressivity and winners / losers, on household arrays.

    - ``rank_income``: household income of the ranking concept (CEQ: market income, baseline); people are
      ranked by its per-capita value into person-weighted deciles, kept for every table;
    - ``instruments``: variable -> (sign, baseline values, reform values) by household; sign -1 for a tax;
    - ``welfare_baseline`` / ``welfare_reform``: household income whose change defines winners and losers;
    - ``incomes``: concept -> household values (baseline), for Reynolds-Smolensky and reranking;
    - ``tolerance``: change per capita (currency units per year) below which a person is unchanged.

    Returns ``incidence`` (side -> table decile x instrument, % of the ranking income, positive for a
    benefit, negative for a tax), ``progressivity`` (instrument -> concentration coefficient and Kakwani
    index, baseline and reform; Kakwani > 0 is progressive for a tax and for a benefit), ``redistribution``
    (concept -> Gini, concentration along the ranking concept, Reynolds-Smolensky = Gini of the ranking
    concept minus concentration, reranking = Gini minus concentration) and ``winners`` (decile ->
    :data:`WINNERS_COLUMNS`; ``gain_over_5_pct`` and ``loss_over_5_pct`` are the shares of people whose change exceeds
    :data:`LARGE_CHANGE` of their baseline welfare per capita, a subset of winners and losers; with a baseline
    welfare of zero or less, every winner or loser counts there), plus ``counts`` (unweighted households by decile,
    ``households``, and by disjoint change group, :data:`CHANGE_GROUPS`), read and dropped by the disclosure control.
    """
    weights = ceq.person_weights(household_weight, people)
    rank = ceq.per_capita(rank_income, people)
    deciles = ceq.decile_labels(rank, weights)
    gini_rank = ceq.gini(rank, weights)

    incidence = {}
    for side, position in (("baseline", 1), ("reform", 2)):
        columns = {}
        for variable, entry in instruments.items():
            sign, values = entry[0], entry[position]
            columns[variable] = 100.0 * sign * ceq.incidence_by_group(values, rank_income, deciles, household_weight)
        table = pd.DataFrame(columns)
        table.index.name = "decile"
        incidence[side] = table

    rows = {}
    for variable, (sign, baseline, reform) in instruments.items():
        row = {}
        for side, values in (("baseline", baseline), ("reform", reform)):
            concentration = ceq.concentration_coefficient(ceq.per_capita(values, people), rank, weights)
            row[f"concentration_{side}"] = concentration
            row[f"kakwani_{side}"] = concentration - gini_rank if sign < 0 else gini_rank - concentration
        rows[variable] = row
    progressivity = pd.DataFrame.from_dict(rows, orient="index")
    progressivity.index.name = "instrument"

    rows = {}
    for concept, values in incomes.items():
        per_capita = ceq.per_capita(values, people)
        gini = ceq.gini(per_capita, weights)
        concentration = ceq.concentration_coefficient(per_capita, rank, weights)
        rows[concept] = {"gini": gini, "concentration": concentration,
                         "reynolds_smolensky": gini_rank - concentration, "reranking": gini - concentration}
    redistribution = pd.DataFrame.from_dict(rows, orient="index")
    redistribution.index.name = "concept"

    base = ceq.per_capita(welfare_baseline, people)
    change = ceq.per_capita(welfare_reform, people) - base
    large = np.where(base > 0, np.abs(change) > LARGE_CHANGE * np.where(base > 0, base, 1.0), True)
    frame = pd.DataFrame({"decile": deciles, "w": weights, "change": change, "large": large})
    rows, counts = {}, {}
    for decile, group in frame.groupby("decile"):
        gain, loss = group["change"] > tolerance, group["change"] < -tolerance
        counts[int(decile)] = {"households": len(group), "gain_over_5": int((gain & group["large"]).sum()),
                               "gain_under_5": int((gain & ~group["large"]).sum()),
                               "unchanged": int((~gain & ~loss).sum()),
                               "loss_under_5": int((loss & ~group["large"]).sum()),
                               "loss_over_5": int((loss & group["large"]).sum())}
        total = group["w"].sum()
        shares = {key: 100.0 * group.loc[mask, "w"].sum() / total if total else float("nan")
                  for key, mask in (("winners_pct", group["change"] > tolerance),
                                    ("gain_over_5_pct", (group["change"] > tolerance) & group["large"]),
                                    ("losers_pct", group["change"] < -tolerance),
                                    ("loss_over_5_pct", (group["change"] < -tolerance) & group["large"]),
                                    ("unchanged_pct", group["change"].abs() <= tolerance))}
        rows[int(decile)] = {**shares, "mean_change_per_capita": ceq.weighted_mean(group["change"], group["w"])}
    winners = pd.DataFrame.from_dict(rows, orient="index", columns=list(WINNERS_COLUMNS))
    winners.index.name = "decile"
    counts = pd.DataFrame.from_dict(counts, orient="index", columns=["households", *CHANGE_GROUPS])
    counts.index.name = "decile"
    return {"incidence": incidence, "progressivity": progressivity, "redistribution": redistribution,
            "winners": winners, "counts": counts}


def extended_to_records(extended: dict) -> dict:
    """JSON-ready form of :func:`extended_statistics` output."""
    if not extended:
        return {}
    return {"incidence": {side: table.reset_index().to_dict(orient="records")
                          for side, table in extended["incidence"].items()},
            **{key: extended[key].reset_index().to_dict(orient="records")
               for key in ("progressivity", "redistribution", "winners")}}
