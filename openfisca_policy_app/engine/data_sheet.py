"""Identity card of the dataset behind a result, for the « Data » page (LAB-14, item A2 of a-rattraper-policyengine).

Built from what the engine already knows, plus two optional hooks of :class:`~openfisca_policy_app.engine.Country`:

- :meth:`Country.data_manifest`: the manifest of the sealed dataset in use (``dataset_releases`` format v1, English
  keys, or the ``fiche.json`` of ceq-tunisie, French keys; both read by :func:`normalized_manifest`);
- :meth:`Country.data_description`: rows describing the survey (producer, field period, coverage).

The sheet (:func:`data_sheet`) is a plain dict, language-independent except the country's description:

- ``survey``: label and year of the survey, rows of :meth:`Country.data_description`;
- ``chain``: steps from the survey to the simulation, each ``{"step", "items"}`` with ``items`` a list of
  ``(key, value)``: ``source`` (source files: names only, never paths, and short SHA-256), ``builder`` (commit, code
  fingerprint, date), ``dataset`` (name or fingerprint; files by builder step, key ``files:<step>``, value
  ``{"count", "bytes", "names"}``; checks passed / total and the failed ones), ``model`` (versions);
- ``sample``: households and people of the sample, households and people represented (sums of weights);
- ``counts``: the counts the builder recorded in the manifest (tables, rows); a count below the disclosure threshold
  (``0 < count < n``, :func:`openfisca_policy_app.engine.disclosure.min_cell_size`) becomes ``nan`` (LAB-12);
- ``concepts``: income concepts (variable, label key, poverty line);
- ``revenues``: published figures against simulated ones and their pass-through coefficient (published / simulated),
  from :meth:`Country.revenue_targets` through the baseline result; shown, never applied; ``[]`` without targets.

The other figures are whole-sample ones, above any disclosure threshold.
"""

from __future__ import annotations

from pathlib import PurePath

from openfisca_policy_app.engine.disclosure import min_cell_size

SHORT_HASH = 12


def normalized_manifest(manifest: dict | None) -> dict:
    """``manifest`` in the English keys of ``dataset_releases`` v1 (``created_at``, ``git``, ``code_fingerprint``,
    ``sources``, ``files``, ``counts``, ``checks``, ``extra``); ``{}`` for none."""
    if not manifest:
        return {}
    if "fichiers" in manifest:                     # fiche.json of ceq-tunisie (dataset_releases.FORMAT_CEQ_FICHE)
        g = manifest.get("git", {})
        known = {"annee", "cree_le", "git", "empreinte_code_builder", "python", "options", "sources", "fichiers",
                 "effectifs", "controles", "schema"}
        return {"created_at": manifest.get("cree_le", ""),
                "git": {"commit": g.get("commit", ""), "dirty": g.get("modifications_non_commitees", False)},
                "code_fingerprint": manifest.get("empreinte_code_builder"),
                "sources": manifest.get("sources", {}),
                "files": {n: {"step": e.get("etape", ""), "bytes": e.get("octets", 0)}
                          for n, e in manifest["fichiers"].items()},
                "counts": manifest.get("effectifs", {}), "checks": manifest.get("controles", {}),
                "extra": {"year": manifest.get("annee"), **{k: v for k, v in manifest.items() if k not in known}}}
    return {key: manifest.get(key, default) for key, default in
            (("created_at", ""), ("git", {}), ("code_fingerprint", None), ("sources", {}), ("files", {}),
             ("counts", {}), ("checks", {}), ("extra", {}))}


def _short(value) -> str:
    return str(value or "")[:SHORT_HASH]


def chain(manifest: dict, fingerprint: str | None, versions: dict | None) -> list[dict]:
    """Steps from the survey files to the simulation (see the module docstring); a step without content is left out."""
    m = normalized_manifest(manifest)
    steps = []
    sources = [(PurePath(path).name, _short(sha)) for path, sha in sorted(m.get("sources", {}).items())]
    if sources:
        steps.append({"step": "source", "items": [(name, sha) for name, sha in sources]})
    git = m.get("git") or {}
    builder = []
    if git.get("commit"):
        builder.append(("commit", str(git["commit"])[:7] + (" (+)" if git.get("dirty") else "")))
    if m.get("code_fingerprint"):
        builder.append(("code_fingerprint", _short(m["code_fingerprint"])))
    if m.get("created_at"):
        builder.append(("created_at", str(m["created_at"])))
    if builder:
        steps.append({"step": "builder", "items": builder})
    dataset = [("name", fingerprint)] if fingerprint else []
    by_step: dict[str, list] = {}
    for name, entry in sorted(m.get("files", {}).items()):
        by_step.setdefault(str(entry.get("step") or "-"), []).append((name, int(entry.get("bytes") or 0)))
    for step, files in by_step.items():
        size = sum(b for _, b in files)
        dataset.append((f"files:{step}", {"count": len(files), "bytes": size, "names": [n for n, _ in files]}))
    checks = m.get("checks") or {}
    if checks:
        failed = sorted(k for k, ok in checks.items() if not ok)
        dataset.append(("checks", f"{len(checks) - len(failed)}/{len(checks)}" + (f" ; {', '.join(failed)}"
                                                                                   if failed else "")))
    if dataset:
        steps.append({"step": "dataset", "items": dataset})
    if versions:
        steps.append({"step": "model", "items": sorted(versions.items())})
    return steps


def masked_counts(counts: dict, n: int) -> dict:
    """``counts`` (possibly nested one level) with the numbers ``0 < value < n`` set to ``nan``."""
    def mask(value):
        if isinstance(value, dict):
            return {k: mask(v) for k, v in value.items()}
        if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < n:
            return float("nan")
        return value
    return {k: mask(v) for k, v in counts.items()}


def data_sheet(country, options, result=None, language: str | None = None) -> dict:
    """Identity card of the dataset of ``options`` (module docstring); ``result`` (a baseline :class:`Result`) gives
    the sample and the versions, else they are left empty."""
    fingerprint = country.data_fingerprint(options)
    try:
        manifest = country.data_manifest(options)
    except Exception:  # noqa: BLE001 -- a missing or unreadable manifest must not break the page
        manifest = None
    provenance = getattr(result, "provenance", None) or {}
    year = country.dataset_year(options)
    threshold = min_cell_size(country)
    return {
        "survey": {"label": country.survey_label(year, language), "year": year,
                   "description": list(country.data_description(options, language))},
        "chain": chain(manifest, fingerprint, provenance.get("versions")),
        "sample": dict(getattr(result, "sample", None) or {}),
        "counts": masked_counts(dict(normalized_manifest(manifest).get("counts") or {}), threshold),
        "min_cell_size": threshold,
        "concepts": [{"variable": c.variable, "label": c.label, "poverty_line": c.poverty_line}
                     for c in country.income_concepts],
        "revenues": list(getattr(result, "revenue_targets", None) or []),
    }
