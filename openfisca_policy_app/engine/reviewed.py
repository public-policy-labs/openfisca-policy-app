"""« Reviewed » mark of the published texts of a lab (AI use policy of the core, Q308 b, ``politique-ia.md``).

A country adapter lists the human reviews of its texts (application labels, fixed pages) in ``reviewed.yml``, at the
root of its Python package (package data, found with :mod:`importlib.resources`; see :meth:`Country.reviewed_path`)::

    - path: public_policy_lab_tunisia        # what was reviewed (adapter, repository or folder)
      lang: ar
      date: 2027-01-05
      by: Prénom Nom                         # a person, never a model
      scope: [shiny/texts.py, app.py:CATALOGUE]   # reviewed files or label catalogues

Each served language without an entry is shown as a first draft (« premier jet, en cours de relecture »). Without any
``reviewed.yml`` (the file is absent or unreadable), the default language, the author's writing language, is not
flagged: otherwise every lab would show all its languages, French included, as drafts until it adds the file. A file
that is present applies the rule to every language, the default one included. Nothing here raises: a missing,
invalid or misplaced file must not break the app.

The deployment calls :func:`unreviewed_languages` (``strict=True`` to warn about the default language too).
"""

from __future__ import annotations

import logging

FILENAME = "reviewed.yml"
FIELDS = ("path", "lang", "date", "by", "scope")

logger = logging.getLogger(__name__)


def load_reviews(path) -> list[dict] | None:
    """Entries of the ``reviewed.yml`` at ``path`` (a path or a :mod:`importlib.resources` traversable), keeping the
    mappings with a ``lang``; ``None`` when there is no file or it cannot be read as a YAML list (logged). An empty
    file is an empty list.

    >>> load_reviews(None) is None
    True
    """
    if path is None:
        return None
    try:
        if not path.is_file():
            return None
        text = path.read_text(encoding="utf-8")
        import yaml  # PyYAML, a dependency of openfisca-core

        data = yaml.safe_load(text)
    except Exception as exc:  # noqa: BLE001 -- an unreadable file must not break the app
        logger.warning("%s ignored: %s", path, exc)
        return None
    if data is None:
        return []
    if not isinstance(data, list):
        logger.warning("%s ignored: a list of entries {%s} is expected", path, ", ".join(FIELDS))
        return None
    return [entry for entry in data if isinstance(entry, dict) and str(entry.get("lang") or "").strip()]


def reviewed_languages(country) -> set[str] | None:
    """Languages with at least one review in the ``reviewed.yml`` of ``country``; ``None`` without a readable file."""
    try:
        path = country.reviewed_path()
    except Exception as exc:  # noqa: BLE001 -- an overridden hook must not break the app
        logger.warning("reviewed_path of %s failed: %s", type(country).__name__, exc)
        return None
    entries = load_reviews(path)
    if entries is None:
        return None
    return {str(entry["lang"]).strip() for entry in entries}


def unreviewed_languages(country, languages, strict: bool = False) -> list[str]:
    """Languages of ``languages`` (served, default first) to show as a first draft: those without an entry in the
    ``reviewed.yml`` of ``country``. Without a readable file, the default language (first) is spared unless
    ``strict``.
    """
    languages = list(dict.fromkeys(languages))
    reviewed = reviewed_languages(country)
    if reviewed is None:
        return languages if strict else languages[1:]
    return [lang for lang in languages if lang not in reviewed]


def package_file(module: str, filename: str = FILENAME):
    """``filename`` at the root of the top-level package of ``module`` (a traversable), or ``None`` (no package,
    e.g. ``__main__``)."""
    from importlib import resources

    package = (module or "").split(".")[0]
    if not package or package == "__main__":
        return None
    try:
        return resources.files(package) / filename
    except Exception:  # noqa: BLE001 -- a module that is not a package
        return None
