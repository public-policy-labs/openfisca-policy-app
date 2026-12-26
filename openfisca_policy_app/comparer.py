"""Typical households before / after a change of the legislation package (or of the adapter): snapshot, then compare.

Measure the effect of a model release on a country app before publishing it::

    # in the environment of the app, current version
    POLICY_APP_COUNTRY=<country> python -m openfisca_policy_app.comparer snapshot /tmp/before.json
    # same environment with the candidate version (e.g. ``uv run --with "<model>==<version>"`` or an editable install)
    POLICY_APP_COUNTRY=<country> python -m openfisca_policy_app.comparer snapshot /tmp/after.json
    # no environment needed
    python -m openfisca_policy_app.comparer compare /tmp/before.json /tmp/after.json [--max 20] [--tolerance 0.01]

French aliases: ``calculer`` for ``snapshot``, ``comparer`` for ``compare``. The options are the country defaults
(``POLICY_APP_YEAR``, ``POLICY_APP_MICRODATA``… as read by the adapter).

A snapshot holds every reading of the adapter (``typical_readings``) for every predefined household, on a grid of
wages around the household's wage (0 and 0.5, 1, 1.5, 2, 5, 10, 30 times it), each step amount and each component
amount rounded to the cent, under keys ``reading|household|wage|step[.component]``; plus the country code, the
simulated year and the versions of the stack (engine, adapter, legislation). ``compare`` prints the number of
differences then the first ones (``--markdown``: a report for a pull request) and exits with 1 when there is one
(a missing key is always a difference; amounts differ when ``|after - before| > tolerance``).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence

FACTORS = (0.5, 1, 1.5, 2, 5, 10, 30)
COUNTRY_VARIABLE = "POLICY_APP_COUNTRY"


def wages_of(household) -> list[float]:
    base = household.wage or 0
    return sorted({0.0, *(base * f for f in FACTORS)}) if base else [0.0]


def snapshot(country, options=None, language: str = "fr") -> dict:
    """Amounts of every typical-household cascade of ``country`` (see the module docstring)."""
    from openfisca_policy_app.engine import typical_households as engine
    from openfisca_policy_app.engine.provenance import versions

    options = country.default_options() if options is None else options
    values: dict[str, float] = {}
    for reading in engine.readings(country, language):
        for key, household in country.typical_households(options, language).items():
            wages = wages_of(household)
            for wage, steps in zip(wages, engine.grid_cascades(country, household, wages, options, reading),
                                   strict=True):
                for step in steps:
                    prefix = f"{reading}|{key}|{round(wage)}|{step['key']}"
                    values[prefix] = round(float(step["amount"]), 2)
                    for component in step.get("components") or []:
                        values[f"{prefix}.{component.get('key')}"] = round(float(component.get("amount", 0)), 2)
    try:
        stack = versions(country, country.reference_system())
    except Exception:  # noqa: BLE001 — versions are informative only
        stack = versions(country)
    return {"country": country.code, "year": country.year(options), "versions": stack, "values": values}


def differences(before: Mapping, after: Mapping,
                tolerance: float = 0.0) -> list[tuple[str, float | None, float | None]]:
    """``(key, before, after)`` for each amount missing on one side or differing by more than ``tolerance``."""
    a, b = before["values"], after["values"]
    out = []
    for key in sorted(set(a) | set(b)):
        x, y = a.get(key), b.get(key)
        if x is None or y is None or abs(y - x) > tolerance:
            out.append((key, x, y))
    return out


def changed_versions(before: Mapping, after: Mapping) -> dict[str, tuple[str | None, str | None]]:
    a, b = before.get("versions") or {}, after.get("versions") or {}
    return {k: (a.get(k), b.get(k)) for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)}


def report(before: Mapping, after: Mapping, tolerance: float = 0.0, limit: int = 20, markdown: bool = False) -> str:
    gaps = differences(before, after, tolerance)
    total = len(set(before["values"]) | set(after["values"]))
    lines = []
    if (before.get("country"), before.get("year")) != (after.get("country"), after.get("year")):
        lines.append(f"warning: country/year differ {before.get('country')}/{before.get('year')} "
                     f"≠ {after.get('country')}/{after.get('year')}")
    for name, (x, y) in changed_versions(before, after).items():
        lines.append(f"{'- ' if markdown else ''}{name}: {x or '-'} → {y or '-'}")
    lines.append(f"{len(gaps)} difference(s) out of {total} amounts"
                 + (f" (tolerance {tolerance:g})" if tolerance else ""))
    if markdown and gaps:
        lines += ["", "| key | before | after |", "|---|---:|---:|"]
        lines += [f"| `{k}` | {_show(x)} | {_show(y)} |" for k, x, y in gaps[:limit]]
    else:
        lines += [f"  {k} : {_show(x)} → {_show(y)}" for k, x, y in gaps[:limit]]
    if len(gaps) > limit:
        lines.append(f"… and {len(gaps) - limit} more")
    return "\n".join(lines)


def _show(value) -> str:
    return "-" if value is None else f"{value:.2f}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m openfisca_policy_app.comparer",
                                     description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    take = commands.add_parser("snapshot", aliases=["calculer"], help="write the amounts of the typical households")
    take.add_argument("output")
    take.add_argument("--country", default=os.environ.get(COUNTRY_VARIABLE),
                      help=f"registry name (default: {COUNTRY_VARIABLE})")
    take.add_argument("--language", default="fr")
    diff = commands.add_parser("compare", aliases=["comparer"], help="compare two snapshots (exit 1 if they differ)")
    diff.add_argument("before")
    diff.add_argument("after")
    diff.add_argument("--max", type=int, default=20, dest="limit")
    diff.add_argument("--tolerance", type=float, default=0.0)
    diff.add_argument("--markdown", action="store_true")
    arguments = parser.parse_args(argv)
    if arguments.command in ("snapshot", "calculer"):
        if not arguments.country:
            parser.error(f"no country: give --country or set {COUNTRY_VARIABLE}")
        from openfisca_policy_app.engine.registry import load_country

        country = load_country(arguments.country)
        data = snapshot(country, language=arguments.language)
        with open(arguments.output, "w") as f:
            json.dump(data, f, ensure_ascii=False, sort_keys=True)
        print(f"{arguments.output}: {data['country']}, year {data['year']}, {len(data['values'])} amounts")
        return 0
    before, after = (json.load(open(path)) for path in (arguments.before, arguments.after))
    print(report(before, after, arguments.tolerance, arguments.limit, arguments.markdown))
    return 1 if differences(before, after, arguments.tolerance) else 0


if __name__ == "__main__":
    sys.exit(main())
