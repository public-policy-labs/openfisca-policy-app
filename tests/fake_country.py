"""A fake country without data: a tiny tax-benefit system and 40 synthetic households.

It exercises the whole ``Country`` contract (scales, rates, amounts, person and household variables,
weights) and serves as a template for a real adapter. Nothing is read from disk.
"""

from __future__ import annotations

import numpy as np
from openfisca_core.entities import build_entity
from openfisca_core.model_api import YEAR, Variable
from openfisca_core.parameters import ParameterNode
from openfisca_core.simulations import SimulationBuilder
from openfisca_core.taxbenefitsystems import TaxBenefitSystem

from openfisca_policy_app.engine import Aggregate, Catalog, Country, IncomeConcept, ParameterSection, Scenario

YEAR_ = 2024

Person = build_entity(key="person", plural="persons", label="Person", is_person=True)
Household = build_entity(key="household", plural="households", label="Household",
                         roles=[{"key": "member", "plural": "members", "label": "Member"}])

PARAMETERS = {
    "taxes": {
        "income_tax": {
            "metadata": {"threshold_unit": "currency", "rate_unit": "/1"},
            "brackets": [
                {"threshold": {"2023-01-01": 0}, "rate": {"2023-01-01": 0.0}},
                {"threshold": {"2023-01-01": 5000, "2024-01-01": 6000}, "rate": {"2023-01-01": 0.2}},
                {"threshold": {"2023-01-01": 20000}, "rate": {"2023-01-01": 0.3, "2024-01-01": 0.35}},
            ],
        },
        "vat": {"rate": {"values": {"2023-01-01": 0.18}, "metadata": {"unit": "/1"}}},
    },
    "benefits": {
        "basic_income": {"values": {"2023-01-01": 600, "2024-01-01": 700}, "metadata": {"unit": "currency"}},
        "income_ceiling": {"values": {"2023-01-01": 8000}, "metadata": {"unit": "currency"}},
    },
}


class salary(Variable):
    value_type = float
    entity = Person
    definition_period = YEAR


class income_tax(Variable):
    value_type = float
    entity = Person
    definition_period = YEAR

    def formula(person, period, parameters):
        return parameters(period).taxes.income_tax.calc(person("salary", period))


class household_weight(Variable):
    value_type = float
    entity = Household
    definition_period = YEAR
    default_value = 1.0


class number_of_people(Variable):
    value_type = int
    entity = Household
    definition_period = YEAR

    def formula(household, period):
        return household.nb_persons()


class market_income(Variable):
    value_type = float
    entity = Household
    definition_period = YEAR

    def formula(household, period):
        return household.sum(household.members("salary", period))


class basic_income(Variable):
    value_type = float
    entity = Household
    definition_period = YEAR

    def formula(household, period, parameters):
        p = parameters(period).benefits
        eligible = household("market_income", period) / household("number_of_people", period) < p.income_ceiling
        return eligible * p.basic_income * household("number_of_people", period)


class disposable_income(Variable):
    value_type = float
    entity = Household
    definition_period = YEAR

    def formula(household, period):
        taxes = household.sum(household.members("income_tax", period))
        return household("market_income", period) - taxes + household("basic_income", period)


class value_added_tax(Variable):
    value_type = float
    entity = Household
    definition_period = YEAR

    def formula(household, period, parameters):
        rate = parameters(period).taxes.vat.rate
        return household("disposable_income", period) * rate / (1 + rate)


class consumable_income(Variable):
    value_type = float
    entity = Household
    definition_period = YEAR

    def formula(household, period):
        return household("disposable_income", period) - household("value_added_tax", period)


class FakeTaxBenefitSystem(TaxBenefitSystem):
    def __init__(self):
        super().__init__([Person, Household])
        self.add_variables(salary, income_tax, household_weight, number_of_people, market_income, basic_income,
                           disposable_income, value_added_tax, consumable_income)
        self.parameters = ParameterNode("", data=PARAMETERS)


def synthetic_data(n_households: int = 40, seed: int = 0) -> dict:
    """Household sizes, weights and person salaries (deterministic)."""
    rng = np.random.default_rng(seed)
    sizes = rng.integers(1, 6, n_households)
    weights = rng.uniform(50, 150, n_households).round(1)
    salaries = np.where(rng.random(sizes.sum()) < 0.6, rng.lognormal(9, 0.8, sizes.sum()), 0.0).round(0)
    return {"sizes": sizes, "weights": weights, "salaries": salaries}


_SYSTEM = None


def reference_system() -> FakeTaxBenefitSystem:
    global _SYSTEM
    if _SYSTEM is None:
        _SYSTEM = FakeTaxBenefitSystem()
    return _SYSTEM


def build_simulation(system, data: dict, period: str):
    sizes = data["sizes"]
    persons = [f"p{i}" for i in range(int(sizes.sum()))]
    households = [f"h{i}" for i in range(len(sizes))]
    builder = SimulationBuilder()
    builder.create_entities(system)
    builder.declare_person_entity("person", persons)
    household = builder.declare_entity("household", households)
    builder.join_with_persons(household, np.repeat(households, sizes), ["member"] * len(persons))
    simulation = builder.build(system)
    simulation.set_input("salary", period, data["salaries"])
    simulation.set_input("household_weight", period, data["weights"])
    return simulation


class FakeCountry(Country):
    code = "xx"
    #: Synthetic data: no disclosure control (LAB-12).
    min_cell_size = 0
    name = "country.name"
    currency = "XX$"
    survey_year = YEAR_
    aggregates = (
        Aggregate("income_tax", "aggregate.income_tax", sign=-1, group="direct_taxes"),
        Aggregate("value_added_tax", "aggregate.vat", sign=-1, group="indirect_taxes"),
        Aggregate("basic_income", "aggregate.basic_income", sign=1, group="direct_transfers"),
        Aggregate("disposable_income", "aggregate.disposable_income"),
    )
    income_concepts = (
        IncomeConcept("market_income", "concept.market_income", poverty_line=3000.0),
        IncomeConcept("disposable_income", "concept.disposable_income", poverty_line=3000.0),
        IncomeConcept("consumable_income", "concept.consumable_income"),
    )
    weights = {"household": "household_weight"}
    parameter_sections = (
        ParameterSection("section.taxes", ("taxes.income_tax", "taxes.vat.rate")),
        ParameterSection("section.benefits", ("benefits",)),
    )
    catalog = Catalog({
        "fr": {"country.name": "Pays factice", "section.taxes": "Impôts", "section.benefits": "Prestations",
               "aggregate.income_tax": "Impôt sur le revenu",
               "aggregate.vat": "TVA", "aggregate.basic_income": "Revenu de base",
               "aggregate.disposable_income": "Revenu disponible", "concept.market_income": "Revenu de marché",
               "concept.disposable_income": "Revenu disponible", "concept.consumable_income": "Revenu consommable"},
        "en": {"country.name": "Fake country", "section.taxes": "Taxes", "section.benefits": "Benefits",
               "aggregate.income_tax": "Income tax", "aggregate.vat": "VAT",
               "aggregate.basic_income": "Basic income", "aggregate.disposable_income": "Disposable income",
               "concept.market_income": "Market income", "concept.disposable_income": "Disposable income"},
    })

    def __init__(self, n_households: int = 40):
        self.data = synthetic_data(n_households)
        self.built = []      # simulation names built by each call (checks the no-change safeguard)

    def reference_system(self):
        return reference_system()

    def build_scenario(self, options, reform) -> Scenario:
        period = str(self.year(options))
        system = self.reference_system()
        simulations = {"baseline": build_simulation(system, self.data, period)}
        if reform is not None:
            simulations["reform"] = build_simulation(reform(system), self.data, period)
        self.built.append(tuple(simulations))
        return Scenario(simulations=simulations, period=period)


COUNTRY = FakeCountry()
