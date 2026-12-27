"""Disclosure control of results drawn from non-public microdata (LAB-12, item C6 of a-rattraper-policyengine).

Rule: a figure computed on fewer than ``n`` households of the sample (``0 < count < n``) is not shown; it becomes
``nan`` (``—`` on screen, ``NaN`` in the export). A count of zero is shown: it describes no household. ``n`` is
:attr:`Country.min_cell_size` (default :data:`DEFAULT_MIN_CELL_SIZE`), which the deployment may raise with the
environment variable :data:`ENVIRONMENT_VARIABLE`; ``0`` turns the control off (synthetic or public data).

Cells checked, on unweighted household counts computed by the statistics (``counts``), then dropped from the result
so that they are never displayed, exported or sent to the interface:

- the whole result when the sample has fewer than ``n`` households (aggregates included);
- each decile row (mean income by decile, net incidence) with fewer than ``n`` households; a country whose
  ``statistics`` hook gives no decile counts has its decile tables masked unless the sample has at least ``10 n``
  households;
- the poverty headcount of a concept with fewer than ``n`` poor households;
- winners and losers by decile: each share whose households number fewer than ``n``, and each share that would let a
  masked one be recomputed (secondary suppression): « winners » and « more than 5 % » give the winners under 5 %, so
  « more than 5 % » is masked when that difference is a small cell; winners, losers and unchanged sum to 100 %, so a
  single masked one drags the smallest other one with it, and all three go when the masked ones together still make a
  small cell (their sum is 100 % minus the shown one). A decile with fewer than ``n`` households is masked whole.

What the result keeps: ``Result.disclosure`` = threshold and number of masked cells (exported).
"""

from __future__ import annotations

import os

import numpy as np
import pandas as pd

DEFAULT_MIN_CELL_SIZE = 10
ENVIRONMENT_VARIABLE = "POLICY_APP_MIN_CELL_SIZE"


def min_cell_size(country) -> int:
    """Threshold of ``country``: the environment variable when set, else :attr:`Country.min_cell_size`."""
    value = os.environ.get(ENVIRONMENT_VARIABLE, "").strip()
    if value:
        return int(value)
    return int(getattr(country, "min_cell_size", DEFAULT_MIN_CELL_SIZE))


def _small(count, n: int) -> bool:
    return 0 < count < n


def mask_winners(winners: pd.DataFrame, counts: pd.DataFrame, n: int) -> tuple[pd.DataFrame, int]:
    """``winners`` (decile -> shares) with the cells to hide set to ``nan``, and their number."""
    out = winners.copy()
    masked = 0
    for decile in out.index:
        if decile not in counts.index:
            continue
        c = counts.loc[decile]
        if _small(c["households"], n):
            masked += int(out.loc[decile].notna().sum())
            out.loc[decile] = np.nan
            continue
        sizes = {"winners_pct": c["gain_over_5"] + c["gain_under_5"],
                 "losers_pct": c["loss_over_5"] + c["loss_under_5"], "unchanged_pct": c["unchanged"]}
        hide = {column for column, size in sizes.items() if _small(size, n)}
        for over, under, column in (("gain_over_5", "gain_under_5", "gain_over_5_pct"),
                                    ("loss_over_5", "loss_under_5", "loss_over_5_pct")):
            if _small(c[over], n) or _small(c[under], n):
                hide.add(column)
        partition = [column for column in sizes if column not in hide]
        if len(partition) == 2:                    # one masked share of three summing to 100 % would be recomputed
            hide.add(min(partition, key=lambda column: sizes[column]))
        if _small(sum(size for column, size in sizes.items() if column in hide), n):
            hide.update(sizes)                     # the masked shares together are 100 % minus the others
        for column in hide:
            if column in out.columns and pd.notna(out.loc[decile, column]):
                out.loc[decile, column] = np.nan
                masked += 1
    return out, masked


def _mask_rows(table: pd.DataFrame, households: pd.Series | None, n: int, n_sample: int) -> tuple[pd.DataFrame, int]:
    """Rows of ``table`` (indexed by decile) with fewer than ``n`` households set to ``nan``; without counts, all
    rows unless the sample has at least ``10 n`` households."""
    if households is None:
        if n_sample >= 10 * n:
            return table, 0
        return table.astype(float) * np.nan, int(table.notna().to_numpy().sum())
    out = table.copy()
    small = [d for d in out.index if _small(int(households.get(d, 0)), n)]
    masked = int(out.loc[small].notna().to_numpy().sum())
    out.loc[small] = np.nan
    return out, masked


def _mask_statistics(stats: dict, n: int, n_sample: int) -> tuple[dict, int]:
    counts = stats.get("counts") or {}
    decile_counts, poor = counts.get("deciles", {}), counts.get("poor", {})
    masked = 0
    deciles = {}
    for concept, table in stats["deciles"].items():
        deciles[concept], k = _mask_rows(table, decile_counts.get(concept) if counts else None, n, n_sample)
        masked += k
    summary = stats["summary"].copy()
    for concept, count in poor.items():
        if concept in summary.index and _small(count, n) and pd.notna(summary.loc[concept, "headcount"]):
            summary.loc[concept, "headcount"] = np.nan
            masked += 1
    return {key: value for key, value in stats.items() if key != "counts"} | {"summary": summary,
                                                                              "deciles": deciles}, masked


def _mask_extended(extended: dict, n: int, n_sample: int) -> tuple[dict, int]:
    if not extended:
        return extended, 0
    counts = extended.get("counts")
    households = counts["households"] if counts is not None else None
    masked = 0
    incidence = {}
    for side, table in extended["incidence"].items():
        incidence[side], k = _mask_rows(table, households, n, n_sample)
        masked += k
    if counts is not None:
        winners, k = mask_winners(extended["winners"], counts, n)
    else:
        winners, k = _mask_rows(extended["winners"], None, n, n_sample)
    masked += k
    return {key: value for key, value in extended.items() if key != "counts"} | {"incidence": incidence,
                                                                                 "winners": winners}, masked


def _mask_all(result) -> int:
    """Everything of ``result`` set to ``nan`` (sample smaller than the threshold)."""
    masked = 0
    for name in ("aggregates_baseline", "aggregates_reform"):
        values = getattr(result, name)
        masked += sum(1 for v in values.values() if pd.notna(v))
        setattr(result, name, {key: float("nan") for key in values})
    for name in ("stats_baseline", "stats_reform"):
        stats = getattr(result, name)
        masked += int(stats["summary"].notna().to_numpy().sum())
        setattr(result, name, {"summary": stats["summary"].astype(float) * np.nan,
                               "deciles": {c: t.astype(float) * np.nan for c, t in stats["deciles"].items()}})
    if result.extended:
        result.extended = {key: ({s: t.astype(float) * np.nan for s, t in value.items()} if key == "incidence"
                                 else value.astype(float) * np.nan)
                           for key, value in result.extended.items() if key != "counts"}
    return masked


def apply(result, n: int) -> None:
    """Mask the cells of ``result`` below ``n`` households (module docstring) and record it in
    ``result.disclosure``; ``n = 0`` only drops the counts."""
    if n <= 0:
        same = result.stats_reform is result.stats_baseline
        result.stats_baseline = {k: v for k, v in result.stats_baseline.items() if k != "counts"}
        result.stats_reform = result.stats_baseline if same else {k: v for k, v in result.stats_reform.items()
                                                                  if k != "counts"}
        result.extended = {k: v for k, v in result.extended.items() if k != "counts"}
        result.disclosure = {"min_cell_size": 0, "masked_cells": 0}
        return
    n_sample = int(result.n_households)
    if _small(n_sample, n):
        masked = _mask_all(result)
    else:
        same = result.stats_reform is result.stats_baseline
        result.stats_baseline, masked = _mask_statistics(result.stats_baseline, n, n_sample)
        if same:
            result.stats_reform = result.stats_baseline
        else:
            result.stats_reform, k = _mask_statistics(result.stats_reform, n, n_sample)
            masked += k
        result.extended, k = _mask_extended(result.extended, n, n_sample)
        masked += k
    result.disclosure = {"min_cell_size": n, "masked_cells": masked}
