"""The ``Country`` contract: what a country adapter supplies to the generic engine.

An adapter subclasses :class:`Country`, fills the class attributes and implements the two abstract
methods (:meth:`Country.reference_system`, :meth:`Country.build_scenario`). Every other method has a
generic default that an adapter may override to keep its own conventions (cache content, aggregates,
statistics), e.g. to stay bit-for-bit identical to a pre-existing app.

Adapters are discovered through the entry-point group ``openfisca_policy_app.countries``
(:mod:`openfisca_policy_app.engine.registry`)::

    [project.entry-points."openfisca_policy_app.countries"]
    tunisia = "ceq_tunisie.app:COUNTRY"
"""

from __future__ import annotations

import dataclasses
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, TypedDict

import numpy as np

from openfisca_policy_app.engine import statistics
from openfisca_policy_app.engine.i18n import ENGINE_CATALOG, Catalog

BASELINE, REFORM = "baseline", "reform"


class DataDirectory(TypedDict):
    """A data directory to copy to the server (optional deployment contract, 0.13; see
    :meth:`Country.data_directories`).

    ``name``: folder under the instance data directory on the server; ``variable``: environment variable the
    deployment sets to that folder, through which the adapter finds it there; ``source``: absolute path on the
    workstation; ``include``: paths relative to ``source`` to copy (empty: the whole directory, mirrored).
    No field may be empty or contain whitespace.
    """

    name: str
    variable: str
    source: str
    include: list[str]


@dataclass(frozen=True)
class Aggregate:
    """An aggregate shown by the app: ``label`` is a catalog key; ``sign`` is +1 for an income or a
    benefit, -1 for a tax or a contribution; ``group`` is the CEQ group (``direct_taxes``,
    ``indirect_taxes``, ``contributions``, ``direct_transfers``, ``indirect_subsidies``, ``in_kind``,
    ``income``)."""

    variable: str
    label: str
    sign: int = 1
    group: str = "income"


@dataclass(frozen=True)
class IncomeConcept:
    """A CEQ income concept (household variable) with an optional poverty line (per capita, same unit)."""

    variable: str
    label: str
    poverty_line: float | None = None


@dataclass(frozen=True)
class ParameterSection:
    """A group of editable parameters shown together by an interface: ``label`` is a catalog key;
    ``parameters`` are dotted paths of parameters, scales or nodes (a node stands for its scalar and scale
    descendants that have a value at the simulated year)."""

    label: str
    parameters: tuple[str, ...]


@dataclass(frozen=True)
class ColumnLineage:
    """Where an input column of the survey data comes from (0.12, data debugging tools only): ``table`` is the
    entity or produced file (``individu``, ``menage``), ``variables`` the model variables the column feeds, possibly
    qualified ``model:variable`` as in the socle format (empty: read by no variable), ``sources`` the raw survey
    columns it is computed from (``SURVEY.Table:column``), ``step`` the preparation code (``module:function``),
    ``status`` its check against a reference output (``verifiee``, ``arrondi``, ``conditionnelle``,
    ``non_verifiee``, or empty)."""

    table: str
    column: str
    variables: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    step: str = ""
    status: str = ""
    note: str = ""


@dataclass(frozen=True)
class Target:
    """An external figure the simulated data should match (0.12, data debugging tools only).

    ``measure`` is ``sum`` (weighted total of ``variable``) or ``count`` (weighted number of entities of
    ``variable``'s entity meeting ``where``, or where ``variable`` is non-zero when ``where`` is empty).
    ``where`` holds equality filters ``(variable, value)`` on the same entity (an enum compares by item name).
    ``year`` is the year the value refers to (``None``: any simulated year). ``tolerance`` is relative.
    See :meth:`Country.target_value`."""

    variable: str
    value: float
    measure: str = "sum"
    where: tuple[tuple[str, Any], ...] = ()
    year: int | None = None
    label: str = ""
    source: str = ""
    tolerance: float | None = None
    note: str = ""


MEASURES = ("sum", "count")


def lineage_from_socle(data: dict) -> tuple[ColumnLineage, ...]:
    """Lineage of the socle-socio-fiscal format (``Lignage.json()``: ``{"colonnes": [{fichier, nom, etape,
    statut, entrees, cibles, note, ...}]}``), as :class:`ColumnLineage` records."""
    return tuple(
        ColumnLineage(table=c.get("fichier", ""), column=c["nom"], variables=tuple(c.get("cibles") or ()),
                      sources=tuple(c.get("entrees") or ()), step=c.get("etape", ""),
                      status=c.get("statut", ""), note=c.get("note", ""))
        for c in data.get("colonnes", ()))


@dataclass(frozen=True)
class Options:
    """Base options of a simulation request. Countries subclass it (frozen dataclass) to add their own
    fields; :meth:`to_dict` feeds the cache key and the exported result."""

    variant: str = "reference"
    year: int | None = None

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclass
class Scenario:
    """Simulations built by a country: ``simulations["baseline"]`` always; ``simulations["reform"]`` only
    when there are changes. ``native`` keeps the country's own scenario object (survey scenario, etc.)
    for its overridden hooks."""

    simulations: dict[str, Any]
    period: str
    native: Any = None
    extra: dict = field(default_factory=dict)


class Country(ABC):
    """Base class of a country adapter (see module docstring)."""

    #: Short code (``tn``, ``sn``) used by the registry and the deployment.
    code: str = ""
    #: Entry-point name the adapter was loaded under (set by :func:`~openfisca_policy_app.engine.load_country`;
    #: differs from :attr:`code`, e.g. ``senegal`` / ``sn``). Used by the reproduction script.
    registry_name: str = ""
    #: Catalog key of the country name.
    name: str = "country.name"
    #: Currency symbol used in units (``DT``, ``FCFA``).
    currency: str = ""
    survey_year: int = 0
    #: Surveys a visitor may choose (0.15), by year, :attr:`survey_year` (the default) among them. Choosing one
    #: sets ``Options.year``: the survey and the simulated legislation are then of the same year (the adapter
    #: reads the data of ``self.year(options)``). Optional: empty or a single year means no choice offered.
    survey_years: tuple[int, ...] = ()
    #: Aggregates shown by the app, in display order.
    aggregates: tuple[Aggregate, ...] = ()
    #: CEQ income concepts for statistics (Gini, poverty, deciles), in display order.
    income_concepts: tuple[IncomeConcept, ...] = ()
    #: Entity key -> weight variable (e.g. ``{"household": "household_weight"}``).
    weights: dict[str, str] = {}
    #: Key of the household entity and variable of its number of people (per-capita statistics).
    household_entity: str = "household"
    people_variable: str = "number_of_people"
    #: Country texts (merged over the engine catalog).
    catalog: Catalog = Catalog({})
    options_class: type[Options] = Options
    #: Values accepted by ``Options.variant`` (catalog key of each label: ``variant.<value>``), first =
    #: default. Optional (0.2): a country with one variant keeps the default.
    variants: tuple[str, ...] = ("reference",)
    #: Parameters an interface offers for editing, by section. Optional (0.2): empty means none offered.
    parameter_sections: tuple[ParameterSection, ...] = ()
    #: Extended statistics (0.3): concept that ranks people into deciles (default: first income concept,
    #: CEQ market income), concept whose change defines winners and losers (default: last income concept),
    #: and the change per capita under which a person is unchanged (currency units per year).
    rank_concept: str = ""
    welfare_concept: str = ""
    change_tolerance: float = 1.0
    #: Disclosure control (LAB-12): figures computed on fewer households of the sample are masked
    #: (:mod:`openfisca_policy_app.engine.disclosure`); the deployment may set ``POLICY_APP_MIN_CELL_SIZE``. ``0`` only
    #: for synthetic or public data.
    min_cell_size: int = 10

    # --- required -------------------------------------------------------------------------------

    @abstractmethod
    def reference_system(self):
        """Reference tax-benefit system (parameters shown and edited by the app)."""

    @abstractmethod
    def build_scenario(self, options: Options, reform) -> Scenario:
        """Scenario of ``options``; ``reform`` is a ``Reform`` class to apply to the reference system for
        the ``reform`` simulation, or ``None`` (then only ``baseline`` is built)."""

    # --- defaults --------------------------------------------------------------------------------

    def default_options(self) -> Options:
        return self.options_class(year=self.survey_year)

    def year(self, options: Options) -> int:
        """Simulated year (reform changes apply from it)."""
        return int(options.year if options.year is not None else self.survey_year)

    def dataset_year(self, options: Options) -> int:
        """Year of the survey the data of ``options`` come from: the chosen year when :attr:`survey_years`
        offers a choice, else :attr:`survey_year`."""
        return self.year(options) if len(self.survey_years) > 1 else int(self.survey_year)

    def survey_label(self, year: int, language: str | None = None) -> str:
        """Label of the survey of ``year`` in the survey choice (e.g. ``EHCVM 2021``). Optional: the year."""
        return str(year)

    def data_fingerprint(self, options: Options) -> str:
        """Identity of the dataset used under ``options`` (sealed dataset name, hash); part of the cache
        key. Empty for a country without data versioning."""
        return ""

    def data_manifest(self, options: Options) -> dict | None:
        """Manifest of the sealed dataset used under ``options``, as stored (``dataset_releases`` v1 or ``fiche.json``
        of ceq-tunisie), shown by the « Data » page (:mod:`openfisca_policy_app.engine.data_sheet`). Optional (0.22):
        ``None`` by default."""
        return None

    def data_description(self, options: Options, language: str | None = None) -> list[tuple[str, str]]:
        """Rows ``(label, text)`` describing the survey of ``options`` (producer, field period, coverage, sample
        design), shown first on the « Data » page. Optional (0.22): none by default."""
        return []

    def cache_content(self, options: Options, changes: dict[str, float]) -> dict:
        """What the cache key hashes (see :func:`openfisca_policy_app.engine.cache.cache_key`)."""
        return {"options": options.to_dict(), "changes": sorted(changes.items()),
                "dataset": self.data_fingerprint(options)}

    def warnings(self, options: Options, language: str | None = None) -> list[str]:
        """Texts an interface must show next to the results of ``options`` (conventions that are not law,
        missing parts of the model, data limits). Optional (0.2): none by default."""
        return []

    def links(self, language: str | None = None) -> list[tuple[str, str]]:
        """Pages of the country outside the app, as ``(label, url)`` pairs in display order (legal guide,
        parameter explorer, sources), shown under « About ». Optional (0.14): none by default."""
        return []

    def reviewed_path(self):
        """Where the ``reviewed.yml`` of the adapter is (« reviewed » mark of its texts, AI use policy,
        :mod:`openfisca_policy_app.engine.reviewed`): a path or an :mod:`importlib.resources` traversable, or ``None``.
        Default (0.23): ``reviewed.yml`` at the root of the top-level package of the adapter class, as package data
        (declare it in the package data of the adapter so that it is installed with it)."""
        from openfisca_policy_app.engine.reviewed import package_file

        return package_file(type(self).__module__)

    def lineage(self, options: Options) -> tuple[ColumnLineage, ...]:
        """Lineage of the input columns of the dataset used under ``options``. Optional (0.12): read by data
        debugging tools only (tbs-explorer), not by the engine; none by default."""
        return ()

    def targets(self, options: Options) -> tuple[Target, ...]:
        """External figures (calibration margins, administrative counts, national accounts) the simulation of
        ``options`` should match. Optional (0.12): read by data debugging tools only; none by default."""
        return ()

    def revenue_targets(self, scenario: Scenario, options: Options) -> list[dict]:
        """Published figures against their simulated counterpart, for the « Data » page (0.25): one row per
        :class:`Target` of measure ``sum`` of :meth:`targets`, ``{variable, label, year, simulated_year, published,
        simulated, coefficient, source, note}``. ``coefficient`` is the pass-through coefficient published /
        simulated (``nan`` when the simulated value is nil): shown, never applied to any result. ``[]`` when the
        country declares no target; a target whose simulated value cannot be computed is left out, and unreadable
        targets give ``[]``: the page must not break."""
        try:
            targets = tuple(self.targets(options))
        except Exception:  # noqa: BLE001 -- a missing or unreadable targets file must not break the simulation
            return []
        simulated_year = int(str(scenario.period)[:4])
        rows = []
        for target in targets:
            if target.measure != "sum":
                continue
            try:
                simulated = self.target_value(scenario, target)
            except Exception:  # noqa: BLE001 -- variable absent from this system, or without weight
                continue
            rows.append({"variable": target.variable, "label": target.label or target.variable, "year": target.year,
                         "simulated_year": simulated_year, "published": float(target.value),
                         "simulated": float(simulated),
                         "coefficient": float(target.value) / simulated if simulated else float("nan"),
                         "source": target.source, "note": target.note})
        return rows

    # --- deployment (optional, 0.13): read by the deployment script, not by the engine ------------
    # The deployment copies the data an adapter declares, in one of three modes: files (``data_files`` not
    # empty), directories (``data_directories`` not empty), or none (both empty; the deployment then asks for
    # an explicit confirmation that the instance runs without survey data).

    def data_files(self) -> dict[str, str]:
        """Survey files read by the adapter, by ``raw_data.ini`` key (absolute paths on the workstation); the
        deployment copies them and rewrites ``raw_data.ini`` with the same keys. None by default."""
        return {}

    def data_directories(self, options: Options) -> list[DataDirectory]:
        """Directories of sealed datasets used under ``options`` (see :class:`DataDirectory`); the deployment
        copies each one and sets its variable in the service environment. None by default."""
        return []

    def data_problems(self, options: Options) -> list[str]:
        """Reasons to refuse deploying the data of ``options`` (missing or stale dataset), checked on the
        workstation, then on the server with its paths and code. Empty means deployable (the default)."""
        return []

    def target_value(self, scenario: Scenario, target: Target, simulation_name: str = BASELINE) -> float:
        """Simulated counterpart of ``target`` (see :class:`Target`), weighted by the weight of the variable's
        entity (:attr:`weights`), or for a person variable without person weight by its household's weight."""
        if target.measure not in MEASURES:
            raise ValueError(f"unknown measure {target.measure!r} (expected one of {MEASURES})")
        simulation = scenario.simulations[simulation_name]
        system = simulation.tax_benefit_system
        entity = system.get_variable(target.variable, check_existence=True).entity
        period = scenario.period

        def values(name):
            if system.get_variable(name, check_existence=True).entity.key != entity.key:
                raise ValueError(f"filter {name!r} is not on the entity of {target.variable!r} ({entity.key})")
            result = simulation.calculate_add(name, period) if name == target.variable and target.measure == "sum" \
                else simulation.calculate(name, period)
            return result.decode_to_str() if hasattr(result, "decode_to_str") else np.asarray(result)

        weight_variable = self.weights.get(entity.key)
        if weight_variable is not None:
            weights = np.asarray(simulation.calculate(weight_variable, period), dtype=float)
        elif entity.is_person and self.household_entity in self.weights:
            household = simulation.populations[self.household_entity]
            weights = np.asarray(household.project(
                simulation.calculate(self.weights[self.household_entity], period)), dtype=float)
        else:
            raise KeyError(f"no weight variable declared for entity {entity.key!r} (Country.weights)")
        keep = np.ones(len(weights), dtype=bool)
        for name, value in target.where:
            keep &= values(name) == value
        if target.measure == "count":
            if not target.where:
                keep &= values(target.variable) != 0
            return float(weights[keep].sum())
        return float((np.asarray(values(target.variable), dtype=float) * weights)[keep].sum())

    def texts(self) -> Catalog:
        return ENGINE_CATALOG.merged(self.catalog)

    def label(self, key: str, language: str | None = None, **values) -> str:
        return self.texts().text(key, language, **values)

    def household_values(self, scenario: Scenario, variable: str, simulation_name: str) -> np.ndarray:
        """Values of ``variable`` by household (person variables summed over the household)."""
        simulation = scenario.simulations[simulation_name]
        values = np.asarray(simulation.calculate_add(variable, scenario.period), dtype=float)
        entity = simulation.tax_benefit_system.get_variable(variable, check_existence=True).entity
        if entity.is_person:
            household = simulation.populations[self.household_entity]
            values = np.asarray(household.sum(values), dtype=float)
        return values

    def aggregate(self, scenario: Scenario, variable: str, simulation_name: str) -> float:
        """Weighted sum of ``variable``: weight of its entity (from :attr:`weights`); a person variable
        without person weight is summed by household and weighted by the household weight."""
        simulation = scenario.simulations[simulation_name]
        entity = simulation.tax_benefit_system.get_variable(variable, check_existence=True).entity
        weight_variable = self.weights.get(entity.key)
        if weight_variable is None and entity.is_person:
            values = self.household_values(scenario, variable, simulation_name)
            weight_variable = self.weights.get(self.household_entity)
        else:
            values = np.asarray(simulation.calculate_add(variable, scenario.period), dtype=float)
        if weight_variable is None:
            raise KeyError(f"no weight variable declared for entity {entity.key!r} (Country.weights)")
        weights = np.asarray(simulation.calculate(weight_variable, scenario.period), dtype=float)
        return float((values * weights).sum())

    def statistics(self, scenario: Scenario, simulation_name: str) -> dict:
        """CEQ statistics of the income concepts (schema of :func:`statistics.ceq_statistics`)."""
        weight = self.household_values(scenario, self.weights[self.household_entity], simulation_name)
        people = self.household_values(scenario, self.people_variable, simulation_name)
        incomes = {c.variable: self.household_values(scenario, c.variable, simulation_name)
                   for c in self.income_concepts}
        lines = {c.variable: c.poverty_line for c in self.income_concepts}
        return statistics.ceq_statistics(incomes, weight, people, lines)

    def extended_statistics(self, scenario: Scenario) -> dict:
        """Incidence by decile and instrument, Kakwani, Reynolds-Smolensky, winners and losers
        (:func:`statistics.extended_statistics`). Instruments are the aggregates of a fiscal group
        (:data:`statistics.INCIDENCE_GROUPS`). ``scenario`` has a ``reform`` simulation or not (then the
        reform equals the baseline). Return ``{}`` to opt out."""
        if not self.income_concepts:
            return {}
        names = [BASELINE, REFORM if REFORM in scenario.simulations else BASELINE]
        rank = self.rank_concept or self.income_concepts[0].variable
        welfare = self.welfare_concept or self.income_concepts[-1].variable

        def values(variable, name):
            return self.household_values(scenario, variable, name)

        instruments = {a.variable: (a.sign, values(a.variable, names[0]), values(a.variable, names[1]))
                       for a in self.aggregates if a.group in statistics.INCIDENCE_GROUPS}
        return statistics.extended_statistics(
            values(rank, BASELINE), instruments, values(welfare, names[0]), values(welfare, names[1]),
            {c.variable: values(c.variable, BASELINE) for c in self.income_concepts},
            values(self.weights[self.household_entity], BASELINE), values(self.people_variable, BASELINE),
            self.change_tolerance)

    def sample(self, scenario: Scenario) -> dict:
        """Size of the sample and population it represents (« Data » page): ``households``, ``people`` (sample) and
        ``households_represented``, ``people_represented`` (sums of household weights, and of weights times people).
        ``{}`` when the household weight or the number of people cannot be read."""
        try:
            weight = self.household_values(scenario, self.weights[self.household_entity], BASELINE)
            people = self.household_values(scenario, self.people_variable, BASELINE)
        except Exception:  # noqa: BLE001 -- adapters with their own statistics may not expose these variables
            return {}
        return {"households": int(len(weight)), "people": float(people.sum()),
                "households_represented": float(weight.sum()), "people_represented": float((weight * people).sum())}

    def number_of_households(self, scenario: Scenario) -> int:
        return int(scenario.simulations[BASELINE].populations[self.household_entity].count)
