import numpy as np
import pandas as pd
import pytest
from openfisca_ceq.tools import statistics as ceq

from openfisca_policy_app.engine import simulate
from openfisca_policy_app.engine.statistics import extended_statistics
from tests.fake_country import reference_system
from tests.test_simulation import household_frame


def test_incidence_is_recomputed_by_decile_of_market_income(country):
    result = simulate(country, changes={"taxes.vat.rate": 0.2})
    frame = pd.DataFrame(household_frame(country, reference_system(), "2024"))
    per_capita = frame["market_income"] / frame["number_of_people"]
    weights = frame["household_weight"] * frame["number_of_people"]
    frame["decile"] = ceq.decile_labels(per_capita.to_numpy(), weights.to_numpy())
    w = frame["household_weight"]
    by_decile = frame.assign(vat=frame["value_added_tax"] * w, market=frame["market_income"] * w).groupby("decile")
    expected = -100 * by_decile["vat"].sum() / by_decile["market"].sum()
    incidence = result.extended["incidence"]["baseline"]["value_added_tax"]
    # deciles without market income have an infinite incidence: compare the finite ones
    finite = np.isfinite(expected)
    assert finite.sum() >= 5
    np.testing.assert_allclose(incidence[finite], expected[finite], rtol=1e-6)
    assert set(result.extended["incidence"]["baseline"]) == {"income_tax", "value_added_tax", "basic_income"}


def test_a_vat_increase_makes_only_losers(country):
    result = simulate(country, changes={"taxes.vat.rate": 0.2})
    winners = result.extended["winners"]
    assert (winners["winners_pct"] == 0).all()
    np.testing.assert_allclose(winners["losers_pct"] + winners["unchanged_pct"], 100.0)
    assert (winners["mean_change_per_capita"] <= 0).all()
    assert result.extended["progressivity"].loc["value_added_tax", "kakwani_reform"] == pytest.approx(
        result.extended["progressivity"].loc["value_added_tax", "kakwani_baseline"], abs=1e-6)   # same rate


def test_without_change_nobody_wins_or_loses(country):
    result = simulate(country)
    assert (result.extended["winners"]["unchanged_pct"] == 100).all()
    redistribution = result.extended["redistribution"]
    assert redistribution.loc["market_income", "reynolds_smolensky"] == pytest.approx(0, abs=1e-12)
    assert redistribution.loc["disposable_income", "reynolds_smolensky"] > 0       # progressive tax and benefit


def test_extended_statistics_on_a_hand_made_case():
    # two households of one person, equal weights; a flat benefit of 10 to the poorer one
    out = extended_statistics(
        rank_income=np.array([0.0, 100.0]), instruments={"benefit": (1, np.array([10.0, 0.0]), np.array([20.0, 0.0]))},
        welfare_baseline=np.array([10.0, 100.0]), welfare_reform=np.array([20.0, 100.0]),
        incomes={"market": np.array([0.0, 100.0])}, household_weight=np.ones(2), people=np.ones(2))
    progressivity = out["progressivity"].loc["benefit"]
    assert progressivity["concentration_baseline"] < 0 < progressivity["kakwani_baseline"]
    winners = out["winners"]
    assert (winners["winners_pct"] == 50.0).all() and (winners["losers_pct"] == 0.0).all()   # one group of two


def test_tables_and_export(country):
    result = simulate(country, changes={"taxes.vat.rate": 0.2})
    assert list(result.winners_table("fr").columns)[:4] == ["Décile", "Gagnants (%)", "Gagnants : plus de 5 % (%)",
                                                            "Perdants (%)"]
    assert list(result.progressivity_table("en").iloc[:, 0]) == ["Income tax", "VAT", "Basic income"]
    assert "TVA" in result.incidence_table("reform", "fr").columns
    assert set(result.to_dict()["statistics"]["extended"]) == {"incidence", "progressivity", "redistribution",
                                                               "winners"}


def test_gain_and_loss_over_5_pct_on_a_hand_made_case():
    # four one-person households, equal weights, same ranking income (one decile): +4 %, +10 %, -10 %, unchanged
    out = extended_statistics(
        rank_income=np.full(4, 50.0), instruments={},
        welfare_baseline=np.array([100.0, 100.0, 100.0, 100.0]), welfare_reform=np.array([104.0, 110.0, 90.0, 100.0]),
        incomes={}, household_weight=np.ones(4), people=np.ones(4))
    row = out["winners"].iloc[0]
    assert len(out["winners"]) == 1
    assert row["winners_pct"] == 50.0 and row["gain_over_5_pct"] == 25.0
    assert row["losers_pct"] == 25.0 and row["loss_over_5_pct"] == 25.0
    assert row["unchanged_pct"] == 25.0


def test_over_5_pct_shares_are_subsets(country):
    winners = simulate(country, changes={"taxes.vat.rate": 0.2}).extended["winners"]
    assert (winners["loss_over_5_pct"] <= winners["losers_pct"] + 1e-9).all()
    assert (winners["gain_over_5_pct"] == 0).all()
