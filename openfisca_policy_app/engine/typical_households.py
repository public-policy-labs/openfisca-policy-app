"""Typical households (« cas types »): contract of the adapter and pure mechanics of the panel, without Shiny.

A country shows the « Typical households » tab by giving its adapter the duck-typed methods below (contract:
``docs/cas-types-contrat.md``); :class:`~openfisca_policy_app.engine.Country` does not depend on them.

- ``typical_households(options, language) -> dict[str, TypicalHousehold]``: predefined cases, the first is the
  default;
- ``typical_household_fields(language) -> tuple[Field, ...]``: fields of the composition form;
- ``typical_household(values, options) -> TypicalHousehold``: case built from the fields (raises ``ValueError``);
- ``typical_cascades(household, wages, options, reading, reform=None) -> list[list[Step]]``: one cascade per
  point of ``wages`` (the amount of the varying income of the case), computed in one simulation;
- optional ``typical_wage(options) -> WageAxis`` (default :data:`DEFAULT_AXIS`) and
  ``typical_readings(language) -> dict[str, str]`` (default: one reading, ``"ceq"``).

The mechanics come from the Tunisian app (``ceq-tunisie-shiny``, ``cas_types.py``), translated: a cascade is a
list of steps (dicts, see :func:`as_dicts`) starting with an ``absolute`` step; ``relative`` steps add their
amount; ``total`` steps (incomes) repeat the running sum. Steps are unfolded on click (:func:`unfold`), a segment
« From » → « To » of incomes restricts the figures (:func:`truncate`), and the average and marginal rates of the
segment never go beyond disposable income (:func:`rate_target`): steps after it are imputed (indirect taxes, in-kind
transfers from similar survey households) and their jumps come from the change of similar households, not from
the legislation.

>>> cascade = as_dicts([Step("wage", "Wage", 1000, "absolute"), Step("tax", "− Tax", -100),
...                     Step("disposable", "Disposable income", 0, "total"),
...                     Step("vat", "− VAT", -90, imputed="similar households"),
...                     Step("consumable", "Consumable income", 0, "total")])
>>> check_cascade(cascade)
>>> cumulative(cascade)
[1000.0, 900.0, 900.0, 810.0, 810.0]
>>> concepts_of(cascade), disposable_concept(cascade)
(['Wage', 'Disposable income', 'Consumable income'], 'Disposable income')
>>> rate_target(cascade, ("Wage", "Consumable income"))
'Disposable income'
"""

from __future__ import annotations

import dataclasses
import textwrap
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

MEASURES = ("absolute", "relative", "total")
FIELD_KINDS = ("number", "integer", "checkbox", "select", "radio", "text")
#: Points of the wage grid (100 intervals: the browser slides on precomputed points).
N_POINTS = 101
#: Bounds of the maximal wage of the grid chosen by the user, in multiples of the reference.
MIN_MAX, MAX_MAX = 1, 100
#: Width of a tier of the waterfall axis, in multiples of the reference: the axis changes only past 2, 4, 6…
TIER = 2
#: Tolerance (currency units) of the checks and of « zero » steps.
TOLERANCE = 0.5

REDS = ("#e76f51", "#f4a261", "#d62828", "#ee9b00", "#9b2226", "#bb3e03")
GREENS = ("#2a9d8f", "#52b788", "#95d5b2", "#40916c", "#74c69d")
BLUES = ("#0b2545", "#134074", "#1d5c9b", "#2a74bd", "#3b8bd4", "#4ea1e3", "#62b3ee")
CONCEPT_COLOR = "#264653"


# --- Contract ------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Step:
    """A step of a cascade: annual amount of the household, in the country's currency.

    ``measure``: ``absolute`` (starting point), ``relative`` (a step), ``total`` (an income, repeating the running
    sum). ``imputed``: ``None`` when computed by the legislation, else a short text of the method (« similar
    households of the survey »). ``components``: sub-steps unfolded on click, summing to ``amount``."""

    key: str
    label: str
    amount: float = 0.0
    measure: str = "relative"
    imputed: str | None = None
    components: tuple[Step, ...] = ()

    def __post_init__(self):
        if self.measure not in MEASURES:
            raise ValueError(f"measure {self.measure!r} not in {MEASURES}")


@dataclass(frozen=True)
class Field:
    """A field of the composition form, rendered by the generic panel (no country logic in the interface)."""

    key: str
    label: str
    kind: str
    default: object = None
    choices: Mapping[str, str] | None = None
    min: float | None = None
    max: float | None = None
    step: float | None = None
    help: str | None = None

    def __post_init__(self):
        if self.kind not in FIELD_KINDS:
            raise ValueError(f"kind {self.kind!r} not in {FIELD_KINDS}")
        if self.kind in ("select", "radio") and not self.choices:
            raise ValueError(f"field {self.key!r}: choices needed")


@dataclass(frozen=True)
class WageAxis:
    """The income varying along the grid (the « side view »): label, unit, reference (minimum wage…).

    Without ``reference`` the grid is expressed in currency units and ``default_max`` is an amount."""

    label: str
    unit: str
    reference: float | None = None
    reference_label: str | None = None
    default_max: float = 10
    period: str = "month"

    @property
    def base(self) -> float:
        """Unit of the multiples (the reference, or one currency unit)."""
        return float(self.reference) if self.reference else 1.0


@dataclass(frozen=True)
class TypicalHousehold:
    """A case: values of the fields (opaque to the interface) and the amount of its varying income."""

    label: str
    values: Mapping[str, object]
    wage: float

    def key(self, digits: int = 3) -> tuple:
        """Comparison key: values rounded (input fields round predefined amounts)."""
        def rounded(v):
            return round(float(v), digits) if isinstance(v, (int, float)) and not isinstance(v, bool) else v
        return tuple(sorted((k, rounded(v)) for k, v in self.values.items())) + (round(float(self.wage), digits),)


DEFAULT_AXIS = WageAxis("Wage", "")
DEFAULT_READINGS = {"ceq": "ceq"}


def as_dicts(steps: Iterable[Step | Mapping]) -> list[dict]:
    """Steps as dicts (``key``, ``label``, ``amount``, ``measure``, ``imputed``, ``components``), recursively;
    dicts are accepted and completed."""
    out = []
    for s in steps:
        if isinstance(s, Step):
            d = {"key": s.key, "label": s.label, "amount": float(s.amount), "measure": s.measure,
                 "imputed": s.imputed, "components": as_dicts(s.components)}
        else:
            d = {"measure": "relative", "imputed": None, **dict(s)}
            d["amount"] = float(d.get("amount", 0.0))
            d["components"] = as_dicts(d.get("components") or ())
        out.append(d)
    return out


class CascadeError(ValueError):
    """A cascade breaks an invariant of the contract."""


def check_cascade(cascade: Sequence[Mapping], tolerance: float = TOLERANCE) -> None:
    """Raise :class:`CascadeError` unless ``cascade`` (dicts of :func:`as_dicts`) respects the contract:
    starts with an ``absolute`` step; incomes have unique labels; components sum to their parent (recursively);
    computed then imputed (no imputed step before disposable income, only imputed steps or incomes after it).

    >>> check_cascade(as_dicts([Step("a", "A", 1, "total")]))
    Traceback (most recent call last):
    ...
    openfisca_policy_app.engine.typical_households.CascadeError: first step 'A' is not absolute
    """
    if not cascade:
        raise CascadeError("empty cascade")
    if cascade[0]["measure"] != "absolute":
        raise CascadeError(f"first step {cascade[0]['label']!r} is not absolute")
    incomes = [s["label"] for s in cascade if s["measure"] != "relative"]
    if len(set(incomes)) != len(incomes):
        raise CascadeError(f"income labels not unique: {incomes}")

    def components(steps, where):
        for s in steps:
            if s["components"]:
                total = sum(c["amount"] for c in s["components"])
                if abs(total - s["amount"]) > tolerance:
                    raise CascadeError(f"components of {where}{s['label']!r} sum to {total}, not {s['amount']}")
                components(s["components"], f"{where}{s['label']!r} > ")
    components(cascade, "")
    first = next((k for k, s in enumerate(cascade) if s.get("imputed")), None)
    if first is None:
        return
    for s in cascade[first:]:
        if s["measure"] == "relative" and not s.get("imputed"):
            raise CascadeError(f"computed step {s['label']!r} after an imputed step")
    if not any(s["measure"] != "relative" for s in cascade[:first]):
        raise CascadeError("no income before the first imputed step")


def check_grid(cascades: Sequence[Sequence[Mapping]]) -> None:
    """Each cascade is valid and all have the same keys in the same order (zero steps stay, amount 0)."""
    keys = None
    for c in cascades:
        check_cascade(c)
        k = [s["key"] for s in c]
        if keys is None:
            keys = k
        elif k != keys:
            raise CascadeError(f"cascades of the grid differ: {k} != {keys}")


# --- Cascade mechanics ---------------------------------------------------------------------------------------------

class _All:
    """Every step (argument ``unfolded`` of :func:`unfold`: unfold everything)."""

    def __contains__(self, path) -> bool:
        return True


ALL = _All()


def unfold(steps: Sequence[Mapping], unfolded, prefix: str = "") -> list[dict]:
    """Steps where each step whose path (``prefix/key``) is in ``unfolded`` is replaced by its components,
    recursively. Relative step: relative components. Absolute step: first component absolute, the others
    relative, then a total under the step's label. Each step returned carries ``path``, ``parent`` (path of the
    unfolded step, ``None`` at the first level), ``level``, ``unfoldable`` and, for such totals, ``total_of``.

    >>> parts = (Step("w", "Wage", 70), Step("p", "Pension", 30))
    >>> s = as_dicts([Step("m", "Market", 100, "absolute", components=parts), Step("t", "− Tax", -10)])
    >>> [(x["label"], x["measure"], x["level"]) for x in unfold(s, {"m"})]
    [('Wage', 'absolute', 1), ('Pension', 'relative', 1), ('Market', 'total', 0), ('− Tax', 'relative', 0)]
    """
    unfolded = unfolded if isinstance(unfolded, _All) else set(unfolded or ())
    out = []
    for s in steps:
        path = f"{prefix}/{s['key']}" if prefix else s["key"]
        base = {k: v for k, v in s.items() if k != "components"}
        base.setdefault("measure", "relative")
        base.setdefault("imputed", None)
        base |= {"path": path, "parent": prefix or None, "level": path.count("/"),
                 "unfoldable": bool(s.get("components"))}
        if path not in unfolded or not s.get("components") or base["measure"] == "total":
            out.append(base)
            continue
        children = [dict(c, measure=(base["measure"] if k == 0 else "relative"), imputed=base["imputed"])
                    for k, c in enumerate(s["components"])]
        out.extend(unfold(children, unfolded, path))
        if base["measure"] == "absolute":
            out.append(base | {"amount": 0.0, "measure": "total", "unfoldable": False, "total_of": path})
    return out


def toggle(unfolded, step: Mapping) -> set:
    """Unfolded paths after a click on ``step`` (of :func:`unfold`): an unfoldable step unfolds; the total of an
    unfolded step, or a component without components, folds its parent (and descendants)."""
    unfolded = set(unfolded or ())
    if step.get("total_of"):
        target = step["total_of"]
    elif step.get("unfoldable"):
        return unfolded | {step["path"]}
    elif step.get("parent"):
        target = step["parent"]
    else:
        return unfolded
    return {d for d in unfolded if d != target and not d.startswith(target + "/")}


def cumulative(steps: Sequence[Mapping]) -> list[float]:
    """Running sum after each step (absolute steps restart it, totals repeat it)."""
    running, out = 0.0, []
    for s in steps:
        running = float(s["amount"]) if s["measure"] == "absolute" else running + float(s["amount"])
        out.append(running)
    return out


def table_amounts(steps: Sequence[Mapping]) -> list[float]:
    """Amount of each step as the table shows it: the step's own amount, the running sum for a total."""
    return [c if s["measure"] == "total" else float(s["amount"])
            for s, c in zip(steps, cumulative(steps), strict=True)]


def compare(baseline: Sequence[Mapping], reform: Sequence[Mapping]) -> list[dict]:
    """Rows ``{step, baseline, reform, delta}`` of two unfolded cascades of the same case (baseline law, reform),
    aligned on the step paths (:func:`unfold`) in the order of ``baseline``; a step present on one side only
    counts 0 on the other (steps of the reform alone come last). Amounts as in the table (:func:`table_amounts`).

    >>> b = unfold(as_dicts([Step("g", "Gross", 100, "absolute"), Step("t", "− Tax", -10),
    ...                      Step("d", "Disposable", 0, "total")]), ())
    >>> r = [dict(s, amount=-15) if s["key"] == "t" else s for s in b]
    >>> [(x["step"]["key"], x["baseline"], x["reform"], x["delta"]) for x in compare(b, r)]
    [('g', 100.0, 100.0, 0.0), ('t', -10.0, -15.0, -5.0), ('d', 90.0, 85.0, -5.0)]
    """
    def path(s):
        return s.get("path", s["key"])

    amounts = {path(s): a for s, a in zip(reform, table_amounts(reform), strict=True)}
    rows, seen = [], set()
    for s, a in zip(baseline, table_amounts(baseline), strict=True):
        r = amounts.get(path(s), 0.0)
        seen.add(path(s))
        rows.append({"step": s, "baseline": a, "reform": r, "delta": r - a})
    for s, r in zip(reform, table_amounts(reform), strict=True):
        if path(s) not in seen:
            rows.append({"step": s, "baseline": 0.0, "reform": r, "delta": r})
    return rows


def difference(baseline: Sequence[Mapping], reform: Sequence[Mapping]) -> list[dict]:
    """Cascade of the reform minus the baseline (two cascades of :func:`as_dicts`, same case and wage): steps
    matched by ``key`` (recursively in the components), amounts subtracted, so that running sums and incomes are
    differences too and the figures draw it like any cascade. A step of one side only counts 0 on the other; a step
    of the reform alone comes after the step that precedes it in the reform.

    >>> b = as_dicts([Step("g", "Gross", 100, "absolute"), Step("t", "− Tax", -10), Step("d", "Disposable", 0,
    ...               "total")])
    >>> r = as_dicts([Step("g", "Gross", 100, "absolute"), Step("t", "− Tax", -15), Step("c", "+ Credit", 2),
    ...               Step("d", "Disposable", 0, "total")])
    >>> [(s["key"], s["amount"]) for s in difference(b, r)]
    [('g', 0.0), ('t', -5.0), ('c', 2.0), ('d', 0.0)]
    >>> cumulative(difference(b, r))[-1] == cumulative(r)[-1] - cumulative(b)[-1]
    True
    """
    def zero(s):
        return {**s, "amount": 0.0, "components": [zero(c) for c in s.get("components") or ()]}

    def one(b, r):
        if b is None:
            return dict(r, components=[one(None, c) for c in r.get("components") or ()])
        if r is None:
            return {**zero(b), "amount": -float(b["amount"]),
                    "components": [one(c, None) for c in b.get("components") or ()]}
        return {**b, "amount": float(r["amount"]) - float(b["amount"]),
                "components": merged(b.get("components") or (), r.get("components") or ())}

    def merged(bs, rs):
        by_key = {s["key"]: s for s in rs}
        out = [one(s, by_key.get(s["key"])) for s in bs]
        known = {s["key"] for s in bs}
        for k, s in enumerate(rs):
            if s["key"] in known:
                continue
            before = next((rs[j]["key"] for j in range(k - 1, -1, -1) if rs[j]["key"] in known), None)
            at = 0 if before is None else next(i for i, x in enumerate(out) if x["key"] == before) + 1
            out.insert(at, one(None, s))
            known.add(s["key"])
        return out

    return merged(as_dicts(baseline), as_dicts(reform))


def displayed_steps(steps: Sequence[Mapping], always=frozenset(), hidden=frozenset()) -> list[tuple[dict, float]]:
    """Steps kept in the figure with their running sum: without zero relative steps nor totals repeating the
    previous one. ``always``: labels kept even when zero (non-zero elsewhere on the grid, so that the bars stay
    while the wage slides). ``hidden``: incomes removed by the user (the sums do not change)."""
    kept, moved = [], True
    for s, c in zip(steps, cumulative(steps), strict=True):
        if s["measure"] != "relative" and s["label"] in hidden:
            continue
        if s["label"] in always:
            kept.append((s, c))
            moved = s["measure"] == "relative"
        elif s["measure"] == "relative":
            if abs(s["amount"]) >= TOLERANCE:
                kept.append((s, c))
                moved = True
        elif s["measure"] == "absolute" or moved:
            kept.append((s, c))
            moved = False
    return kept


def displayed_labels(cascades: Iterable[Sequence[Mapping]]) -> frozenset:
    """Labels displayed at some point of the grid (argument ``always`` of :func:`displayed_steps`)."""
    return frozenset(s["label"] for c in cascades for s, _ in displayed_steps(c))


def concepts_of(steps: Sequence[Mapping]) -> list[str]:
    """Incomes (non-relative steps), in order, without duplicates."""
    out = []
    for s in steps:
        if s["measure"] != "relative" and s["label"] not in out:
            out.append(s["label"])
    return out


def disposable_concept(steps: Sequence[Mapping]) -> str | None:
    """Last income before the first imputed step (disposable income); the last income without imputed step."""
    last = None
    for s in steps:
        if s.get("imputed") and s["measure"] == "relative":
            return last
        if s["measure"] != "relative":
            last = s["label"]
    return last


def read_segment(concepts: Sequence[str], start, end) -> tuple[str, str] | None:
    """Segment (start income, end income): ``start`` and ``end`` if incomes in this order; else the start kept if
    valid and the end at the last income; else the whole cascade. ``None`` without income."""
    if not concepts:
        return None
    concepts = list(concepts)
    i = concepts.index(start) if start in concepts else 0
    j = concepts.index(end) if end in concepts else len(concepts) - 1
    if j <= i:
        i, j = (i, len(concepts) - 1) if i < len(concepts) - 1 else (0, len(concepts) - 1)
    return concepts[i], concepts[j]


def current_segment(concepts: Sequence[str], segment: tuple[str, str] | None) -> tuple[str, str] | None:
    """``segment`` if both its incomes are among ``concepts``, else re-read against them (:func:`read_segment`).
    A segment kept from another reading or another unfolding may name incomes the current cascade lacks
    (e.g. « Labour cost » after switching to a reading that starts at the gross wage)."""
    if segment is None:
        return read_segment(concepts, None, None)
    if segment[0] in concepts and segment[1] in concepts:
        return segment
    return read_segment(concepts, segment[0], segment[1])


def segment_choices(concepts: Sequence[str], segment: tuple[str, str]) -> tuple[list[str], list[str]]:
    """Incomes offered in « From » (all but the last) and « To » (those after the start)."""
    concepts = list(concepts)
    i = concepts.index(segment[0]) if segment[0] in concepts else 0
    return concepts[:-1], concepts[i + 1:]


def truncate(steps: Sequence[Mapping], segment: tuple[str, str] | None) -> list[dict] | None:
    """Steps from income ``segment[0]`` (rendered as a full bar: absolute at its running sum) to income
    ``segment[1]``, both included; ``steps`` if ``segment`` is ``None``; ``None`` if an income is missing."""
    steps = list(steps)
    if segment is None:
        return steps
    start, end = segment
    sums = cumulative(steps)
    incomes = [k for k, s in enumerate(steps) if s["measure"] != "relative"]
    i = next((k for k in incomes if steps[k]["label"] == start), None)
    if i is None:
        return None
    j = next((k for k in reversed(incomes) if k > i and steps[k]["label"] == end), None)
    if j is None:
        return None
    return [dict(steps[i], measure="absolute", amount=float(sums[i]))] + steps[i + 1:j + 1]


def rate_target(steps: Sequence[Mapping], segment: tuple[str, str]) -> str:
    """End income of the rates: ``segment[1]``, but never beyond disposable income (imputed steps excluded)."""
    concepts = concepts_of(steps)
    disposable = disposable_concept(steps)
    if disposable is None or any(c not in concepts for c in (segment[0], segment[1], disposable)):
        return segment[1]
    if concepts.index(segment[1]) > concepts.index(disposable) > concepts.index(segment[0]):
        return disposable
    return segment[1]


def curves_and_areas(cascades: Sequence[Sequence[Mapping]]) -> tuple[dict, list[dict]]:
    """Curves of the incomes (label -> running sums along the grid) and areas of the instruments (relative
    steps: ``label``, ``low``, ``high``, ``amount`` = high − low, ``imputed``)."""
    model = cascades[0]
    sums = np.array([cumulative(c) for c in cascades])
    concepts, areas = {}, []
    for j, s in enumerate(model):
        if s["measure"] != "relative":
            concepts[s["label"]] = sums[:, j]
        else:
            low = sums[:, j - 1]
            areas.append({"label": s["label"], "low": low, "high": sums[:, j], "amount": sums[:, j] - low,
                          "imputed": s.get("imputed")})
    return concepts, areas


def visible_areas(cascades: Sequence[Sequence[Mapping]]) -> tuple[dict, list[dict]]:
    """:func:`curves_and_areas` without instruments that are zero on the whole grid."""
    concepts, areas = curves_and_areas(cascades)
    return concepts, [a for a in areas if np.nanmax(np.abs(a["amount"])) >= TOLERANCE]


def average_marginal_rates(start, end) -> tuple[np.ndarray, np.ndarray]:
    """Average rate (%) 1 − end / start at each point (NaN if start ≤ 0) and marginal rate 1 − Δend / Δstart
    on each segment of the grid (n − 1 values; NaN if start does not move). Positive: net levy.

    >>> m, g = average_marginal_rates([100, 200], [90, 170])
    >>> [round(float(x), 6) for x in m], [round(float(x), 6) for x in g]
    ([10.0, 15.0], [20.0])
    """
    d, c = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        average = np.where(d > 0, 100.0 * (1.0 - c / np.where(d > 0, d, 1.0)), np.nan)
        dd, dc = np.diff(d), np.diff(c)
        moving = np.abs(dd) > 1e-9
        marginal = np.where(moving, 100.0 * (1.0 - dc / np.where(moving, dd, 1.0)), np.nan)
    return average, marginal


def rate_range(*series, low: float = -20.0, high: float = 60.0, bound: float = 150.0) -> list[float]:
    """Vertical axis of the rates: contains [low, high] and the values, bounded to ± ``bound``."""
    v = np.concatenate([np.asarray(s, dtype=float).ravel() for s in series]) if series else np.array([])
    v = v[np.isfinite(v)]
    lo = min(low, float(v.min())) if v.size else low
    hi = max(high, float(v.max())) if v.size else high
    lo, hi = max(lo, -bound), min(hi, bound)
    margin = 0.05 * (hi - lo)
    return [lo - margin, hi + margin]


# --- Grid of the side view -----------------------------------------------------------------------------------------

def read_max(value, default: float) -> float:
    """Maximal wage of the grid typed by the user (multiples of the reference), bounded to [MIN_MAX, MAX_MAX]."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return float(default)
    return float(default) if not np.isfinite(v) else float(min(max(v, MIN_MAX), MAX_MAX))


def grid_step(base: float, maximum: float, n_points: int = N_POINTS) -> float:
    """Step of the grid and of the slider: a whole currency unit, at least 1."""
    return float(max(1, round(maximum * base / (n_points - 1))))


def wage_grid(base: float, maximum: float, n_points: int = N_POINTS) -> np.ndarray:
    """Wages from 0 to about ``maximum`` × ``base``, at the constant step :func:`grid_step`."""
    return grid_step(base, maximum, n_points) * np.arange(n_points, dtype=float)


def nearest_index(wages, value: float) -> int:
    return int(np.argmin(np.abs(np.asarray(wages, dtype=float) - float(value))))


def grid_index(wages, value: float, tolerance: float = 1e-6) -> int | None:
    """Index of the grid point equal to ``value``, else ``None`` (the case is then computed alone)."""
    i = nearest_index(wages, value)
    return i if abs(float(wages[i]) - float(value)) <= tolerance else None


def ticks(maximum: float) -> np.ndarray:
    """Multiples of the reference marked on the axis (a dozen at most)."""
    step = max(1, int(np.ceil(maximum / 10)))
    return np.arange(0, int(np.floor(maximum)) + 1, step)


def _extent(low: float, high: float, margin: float = 0.12) -> list[float]:
    gap = (high - low) or 1.0
    return [low - (margin * gap if low < 0 else 0.0), high + margin * gap]


def bounds_per_point(groups: Sequence[Sequence[Sequence[Mapping] | None]], n: int) -> tuple[np.ndarray, np.ndarray]:
    """Lowest and highest displayed running sum (and 0) at each grid point, over several sets of cascades."""
    low, high = np.zeros(n), np.zeros(n)
    for cascades in groups:
        for i, steps in enumerate(cascades):
            if steps is None:
                continue
            c = [x for _, x in displayed_steps(steps)]
            if c:
                low[i], high[i] = min(low[i], min(c)), max(high[i], max(c))
    return low, high


def tier(wage: float, base: float, width: int = TIER) -> int:
    """First multiple of ``width`` × ``base`` strictly above ``wage``."""
    return int(width * (np.floor(float(wage) / (width * base) + 1e-9) + 1))


def range_at_wage(wages, low, high, base: float, wage: float, extra=(), width: int = TIER) -> list[float]:
    """Vertical range of the waterfall at ``wage``: the grid points up to its tier (and the cascades ``extra``,
    the case off the grid); the same for every wage of a tier, so the axis moves only past a tier."""
    wages = np.asarray(wages, dtype=float)
    j = int(np.searchsorted(wages, tier(wage, base, width) * base + 1e-6, side="right")) - 1
    j = min(max(j, 0), len(wages) - 1)
    lo, hi = float(np.min(low[:j + 1])), float(np.max(high[:j + 1]))
    for steps in extra:
        c = [x for _, x in displayed_steps(steps)]
        if c:
            lo, hi = min(lo, min(c)), max(hi, max(c))
    return _extent(lo, hi)


def ranges_per_point(wages, low, high, base: float) -> list[list[float]]:
    """:func:`range_at_wage` at each point of the grid (sent to the browser)."""
    return [range_at_wage(wages, low, high, base, w) for w in wages]


# --- Values of the figures -----------------------------------------------------------------------------------------

def concept_colors(concepts: Sequence[str]) -> dict:
    """:data:`BLUES` spread over the incomes (first dark, last light)."""
    if not concepts:
        return {}
    idx = np.linspace(0, len(BLUES) - 1, len(concepts)).round().astype(int) if len(concepts) > 1 else [0]
    return {c: BLUES[i] for c, i in zip(concepts, idx, strict=False)}


def area_colors(areas: Sequence[Mapping]) -> list[str]:
    r = g = 0
    out = []
    for a in areas:
        if np.nanmean(a["amount"]) < 0:
            out.append(REDS[r % len(REDS)])
            r += 1
        else:
            out.append(GREENS[g % len(GREENS)])
            g += 1
    return out


def instrument_colors(cascades: Sequence[Sequence[Mapping]]) -> dict:
    _, areas = visible_areas(cascades)
    return {a["label"]: c for a, c in zip(areas, area_colors(areas), strict=True)}


def step_color(step: Mapping, colors: Mapping | None) -> str:
    if colors and step["label"] in colors:
        return colors[step["label"]]
    if step["measure"] != "relative":
        return CONCEPT_COLOR
    return GREENS[0] if step["amount"] >= 0 else REDS[0]


def short_name(label: str) -> str:
    """Name of an income without its parenthesis (« Market income (labour cost…) »)."""
    return label.split(" (")[0]


def waterfall_values(steps: Sequence[Mapping], token: int = 0, always=frozenset(), colors: Mapping | None = None,
                     hidden=frozenset(), hints: Mapping[str, str] | None = None,
                     number=lambda v: f"{v:,.0f}") -> dict:
    """Attributes of the waterfall trace (bars on ``base``): ``x`` and ``measure`` (the structure) do not change
    while the wage slides, unless a step becomes zero or non-zero; ``y``, ``base``, ``text``, ``customdata``
    (``"<token>|<index>"``) and ``hovertext`` are updated in place. ``names``: raw labels (cross highlight).
    ``hints``: hover hints ``fold``, ``unfold``, ``imputed``."""
    hints = hints or {}
    kept = displayed_steps(steps, always, hidden)
    shown = [s for s, _ in kept]
    values = [c if s["measure"] == "total" else s["amount"] for s, c in kept]
    bases = [c - s["amount"] if s["measure"] == "relative" else 0.0 for s, c in kept]
    labels = [("↳ " * s.get("level", 0)) + s["label"] for s in shown]

    def hint(s):
        text = ""
        if s.get("imputed"):
            text += "<br>" + hints.get("imputed", "imputed") + " : " + str(s["imputed"])
        if s.get("total_of") or (s.get("parent") and not s.get("unfoldable")):
            text += "<br><i>" + hints.get("fold", "click to fold") + "</i>"
        elif s.get("unfoldable"):
            text += "<br><i>" + hints.get("unfold", "click to unfold") + "</i>"
        return text

    return {"x": ["<br>".join(textwrap.wrap(t, 30)) for t in labels], "measure": [s["measure"] for s in shown],
            "y": values, "base": bases, "text": [number(v) for v in values],
            "customdata": [f"{token}|{i}" for i in range(len(shown))],
            "hovertext": [hint(s) for s in shown], "names": [s["label"] for s in shown],
            "colors": [step_color(s, colors) for s in shown],
            "patterns": ["/" if s.get("imputed") else "" for s in shown]}


def browser_grid(wages, cascades: Sequence[Sequence[Mapping]], **values) -> dict | None:
    """Waterfall values (:func:`waterfall_values`) at each point of the grid, sent to the browser so that sliding
    updates the waterfall without a round trip; ``None`` if the structure changes along the grid."""
    vs = [waterfall_values(c, 0, **values) for c in cascades]
    if not vs or any(v["x"] != vs[0]["x"] or v["measure"] != vs[0]["measure"] for v in vs):
        return None
    return {"wages": [float(x) for x in wages], "x": vs[0]["x"], "names": vs[0]["names"],
            "concepts": concepts_of(cascades[0]),
            "y": [[float(y) for y in v["y"]] for v in vs], "base": [[float(b) for b in v["base"]] for v in vs],
            "text": [v["text"] for v in vs], "hovertext": [v["hovertext"] for v in vs]}


# --- Adapter helpers -----------------------------------------------------------------------------------------------

def supported(country) -> bool:
    """The adapter implements the contract (its four mandatory methods)."""
    return all(callable(getattr(country, m, None)) for m in
               ("typical_households", "typical_household_fields", "typical_household", "typical_cascades"))


def wage_axis(country, options, language: str | None = None) -> WageAxis:
    """Axis of the adapter (or the default one); with ``language``, its label, unit and reference label are
    translated when they are keys of the country catalog (``Country.label``)."""
    hook = getattr(country, "typical_wage", None)
    axis = hook(options) if callable(hook) else DEFAULT_AXIS
    if language is None or not hasattr(country, "label"):
        return axis
    return dataclasses.replace(axis, label=country.label(axis.label, language), unit=country.label(axis.unit, language),
                               reference_label=(country.label(axis.reference_label, language)
                                                if axis.reference_label else axis.reference_label))


def readings(country, language: str) -> dict[str, str]:
    hook = getattr(country, "typical_readings", None)
    return dict(hook(language)) if callable(hook) else dict(DEFAULT_READINGS)


def translated(steps: list[dict], translate) -> list[dict]:
    """Steps (dicts) whose ``label`` and ``imputed`` go through ``translate`` (e.g. ``Country.label`` in a
    language: catalog keys are translated, other texts are returned as is), recursively."""
    return [{**s, "label": translate(s["label"]),
             "imputed": translate(s["imputed"]) if s.get("imputed") else s.get("imputed"),
             "components": translated(s["components"], translate)} for s in steps]


def grid_cascades(country, household: TypicalHousehold, wages, options, reading: str, reform=None,
                  check: bool = True, language: str | None = None) -> list[list[dict]]:
    """Cascades of the adapter for each wage of ``wages``, as dicts, checked (:func:`check_grid`). With
    ``language``, step labels and imputation texts that are keys of the country catalog are translated
    (``Country.label``); plain texts are kept."""
    wages = [float(w) for w in wages]
    cascades = [as_dicts(c) for c in country.typical_cascades(household, wages, options, reading, reform)]
    if language is not None and hasattr(country, "label"):
        cascades = [translated(c, lambda text: country.label(text, language)) for c in cascades]
    if len(cascades) != len(wages):
        raise CascadeError(f"{len(cascades)} cascades for {len(wages)} wages")
    if check:
        check_grid(cascades)
    return cascades
