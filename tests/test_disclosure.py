"""Disclosure control (LAB-12): figures computed on fewer than ``n`` sample households are masked."""

import json
import math

import numpy as np
import pandas as pd
import pytest

from openfisca_policy_app.engine import disclosure, simulate
from openfisca_policy_app.engine.statistics import ceq_statistics, extended_statistics
from tests.fake_country import FakeCountry

COLUMNS = ["winners_pct", "gain_over_5_pct", "losers_pct", "loss_over_5_pct", "unchanged_pct",
           "mean_change_per_capita"]


def counts(**values):
    row = {"households": 100, "gain_over_5": 0, "gain_under_5": 0, "unchanged": 100, "loss_under_5": 0,
           "loss_over_5": 0} | values
    return pd.DataFrame([row], index=pd.Index([1], name="decile"))


def winners():
    return pd.DataFrame([[10.0, 5.0, 20.0, 10.0, 70.0, -3.0]], columns=COLUMNS, index=pd.Index([1], name="decile"))


def hidden(table):
    return {column for column in table.columns if table[column].isna().all()}


def test_no_small_cell_masks_nothing():
    out, masked = disclosure.mask_winners(winners(), counts(gain_over_5=20, gain_under_5=20, unchanged=20,
                                                            loss_under_5=20, loss_over_5=20), 10)
    assert masked == 0 and not hidden(out)


def test_zero_is_shown():
    out, masked = disclosure.mask_winners(winners(), counts(), 10)
    assert masked == 0


def test_small_gain_over_5_is_masked_alone():
    out, _ = disclosure.mask_winners(winners(), counts(gain_over_5=3, gain_under_5=30, unchanged=37,
                                                       loss_under_5=15, loss_over_5=15), 10)
    assert hidden(out) == {"gain_over_5_pct"}


def test_winners_minus_large_gains_is_protected():
    # 30 winners of whom 27 gain more than 5 %: showing both would give the 3 others.
    out, _ = disclosure.mask_winners(winners(), counts(gain_over_5=27, gain_under_5=3, unchanged=40,
                                                       loss_under_5=15, loss_over_5=15), 10)
    assert hidden(out) == {"gain_over_5_pct"}


def test_one_masked_share_of_the_partition_drags_the_smallest_other():
    # 4 winners (masked): losers 20 < unchanged 76, so losers go too, else winners = 100 - losers - unchanged.
    out, _ = disclosure.mask_winners(winners(), counts(gain_over_5=0, gain_under_5=4, unchanged=76,
                                                       loss_under_5=10, loss_over_5=10), 10)
    assert hidden(out) == {"winners_pct", "gain_over_5_pct", "losers_pct"}


def test_masked_shares_that_still_sum_to_a_small_cell_take_the_partition_along():
    # 1 winner, 0 unchanged, 99 losers: hiding winners and unchanged still gives their sum, 100 - losers.
    out, _ = disclosure.mask_winners(winners(), counts(gain_under_5=1, unchanged=0, loss_under_5=60, loss_over_5=39),
                                     10)
    assert hidden(out) == {"winners_pct", "gain_over_5_pct", "losers_pct", "unchanged_pct"}


def test_small_decile_is_masked_whole():
    out, masked = disclosure.mask_winners(winners(), counts(households=6, unchanged=6), 10)
    assert hidden(out) == set(COLUMNS) and masked == len(COLUMNS)


def test_counts_of_the_statistics():
    stats = ceq_statistics({"y": np.arange(1.0, 41.0)}, np.ones(40), np.ones(40), {"y": 5.5})
    assert stats["counts"]["deciles"]["y"].sum() == 40 and stats["counts"]["poor"]["y"] == 5
    reform = np.r_[np.full(4, 110.0), np.full(36, 100.0)]
    out = extended_statistics(np.arange(1.0, 41.0), {}, np.full(40, 100.0), reform, {}, np.ones(40), np.ones(40))
    c = out["counts"]
    assert c["households"].sum() == 40 and c.loc[1, "gain_over_5"] == 4 and c["unchanged"].sum() == 36


@pytest.fixture
def country():
    return FakeCountry()


def test_simulate_masks_the_fake_country_at_10(country, monkeypatch):
    monkeypatch.setenv(disclosure.ENVIRONMENT_VARIABLE, "10")
    result = simulate(country, changes={"taxes.vat.rate": 0.2})
    assert result.disclosure["min_cell_size"] == 10 and result.disclosure["masked_cells"] > 0
    # 40 households: deciles of about 4 households, all masked; national figures kept.
    assert result.extended["winners"].isna().all().all()
    assert all(table.isna().all().all() for table in result.stats_reform["deciles"].values())
    assert not math.isnan(result.stats_reform["summary"].iloc[0]["gini"])
    assert all(not math.isnan(v) for v in result.aggregates_reform.values())
    exported = json.loads(result.to_json())
    assert exported["disclosure"] == result.disclosure
    assert "counts" not in result.extended and "counts" not in result.stats_baseline


def test_sample_smaller_than_the_threshold_masks_everything(country, monkeypatch):
    monkeypatch.setenv(disclosure.ENVIRONMENT_VARIABLE, "50")
    result = simulate(country, changes={"taxes.vat.rate": 0.2})
    assert all(math.isnan(v) for v in result.aggregates_reform.values())
    assert result.stats_baseline["summary"].isna().all().all()


def test_threshold_zero_turns_the_control_off(country):
    result = simulate(country, changes={"taxes.vat.rate": 0.2})
    assert result.disclosure == {"min_cell_size": 0, "masked_cells": 0}
    assert not result.extended["winners"].isna().any().any()
    assert "counts" not in result.extended


def test_default_threshold():
    class Bare:
        pass
    assert disclosure.min_cell_size(Bare()) == disclosure.DEFAULT_MIN_CELL_SIZE == 10
