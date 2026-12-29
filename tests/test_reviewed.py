"""« Reviewed » mark (AI use policy, Q308 b): reviewed.yml read without ever breaking the app."""

import pytest

from openfisca_policy_app.engine import reviewed
from openfisca_policy_app.engine.reviewed import load_reviews, package_file, unreviewed_languages
from openfisca_policy_app.shiny.texts import SHINY_CATALOG
from tests.fake_country import FakeCountry

ENTRY = "- {path: lab, lang: %s, date: 2027-01-05, by: Prénom Nom, scope: [shiny/texts.py]}\n"


class Placed(FakeCountry):
    def __init__(self, path):
        super().__init__()
        self.path = path

    def reviewed_path(self):
        return self.path


def write(tmp_path, text):
    path = tmp_path / "reviewed.yml"
    path.write_text(text, encoding="utf-8")
    return path


def test_without_file_the_default_language_is_spared(tmp_path):
    country = Placed(tmp_path / "reviewed.yml")
    assert unreviewed_languages(country, ["fr", "ar", "en"]) == ["ar", "en"]
    assert unreviewed_languages(country, ["fr"]) == []
    assert unreviewed_languages(country, ["fr", "ar"], strict=True) == ["fr", "ar"]


def test_with_a_file_every_language_needs_an_entry(tmp_path):
    country = Placed(write(tmp_path, ENTRY % "ar"))
    assert unreviewed_languages(country, ["fr", "ar", "en"]) == ["fr", "en"]
    country = Placed(write(tmp_path, ENTRY % "fr" + ENTRY % "ar"))
    assert unreviewed_languages(country, ["fr", "ar"]) == []
    assert unreviewed_languages(Placed(write(tmp_path, "")), ["fr"]) == ["fr"]  # empty file: no review yet


@pytest.mark.parametrize("text", ["- [unclosed", "lang: fr\n", "just text", "\t- : :"])
def test_invalid_file_is_ignored_like_a_missing_one(tmp_path, text):
    path = write(tmp_path, text)
    assert load_reviews(path) is None
    assert unreviewed_languages(Placed(path), ["fr", "ar"]) == ["ar"]


def test_entries_without_language_are_skipped(tmp_path):
    path = write(tmp_path, "- {path: lab, by: X}\n- not a mapping\n" + ENTRY % "ar")
    assert [e["lang"] for e in load_reviews(path)] == ["ar"]


def test_a_failing_hook_does_not_break(tmp_path):
    class Broken(FakeCountry):
        def reviewed_path(self):
            raise RuntimeError("boom")

    assert unreviewed_languages(Broken(), ["fr", "es"]) == ["es"]
    assert unreviewed_languages(Placed(tmp_path), ["fr", "es"]) == ["es"]  # a directory, not a file


def test_default_location_is_the_root_of_the_adapter_package():
    path = FakeCountry().reviewed_path()
    assert path is not None and path.name == "reviewed.yml"
    assert str(path.parent).endswith("tests")
    assert package_file("__main__") is None
    assert package_file("") is None
    assert package_file("no_such_package_xyz.app") is None


def test_default_location_reads_package_data(tmp_path, monkeypatch):
    package = tmp_path / "lab_pays"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "reviewed.yml").write_text(ENTRY % "fr", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    assert load_reviews(package_file("lab_pays.app")) and reviewed.reviewed_languages(
        type("C", (), {"reviewed_path": lambda self: package_file("lab_pays.app")})()) == {"fr"}


def test_texts_in_every_language():
    for lang in ("fr", "en", "es", "ar"):
        assert {"about.ai_policy", "about.draft"} <= set(SHINY_CATALOG.texts[lang])
    assert SHINY_CATALOG.text("about.ai_policy", "fr").startswith("Ce lab est rédigé")
    assert SHINY_CATALOG.text("about.ai_policy", "en").startswith("This lab is written")
    assert SHINY_CATALOG.text("about.ai_policy", "es").startswith("Este laboratorio se redacta")
    assert "هذا المختبر" in SHINY_CATALOG.text("about.ai_policy", "ar")


def test_header_notice_and_about(tmp_path):
    from openfisca_policy_app.shiny.app import about_ai, draft_notice

    def t(key):
        return key

    country = Placed(write(tmp_path, ENTRY % "fr"))
    assert draft_notice(country, "fr", ["fr", "ar"], t) is None
    assert "about.draft" in str(draft_notice(country, "ar", ["fr", "ar"], t))
    assert "about.draft" not in str(about_ai(t)) and "about.ai_policy" in str(about_ai(t))
    assert "about.draft" in str(about_ai(t, draft=True))


def test_page_header_flags_only_the_unreviewed_language():
    from openfisca_policy_app.engine.cache import ResultCache
    from openfisca_policy_app.shiny.app import _build

    pages = {lang: _build(FakeCountry(), lang, ["fr", "ar"], [], None, True, ResultCache(2))[0].render()["html"]
             for lang in ("fr", "ar")}
    assert "suite-brouillon" not in pages["fr"]          # no reviewed.yml: the default language is spared
    assert "suite-brouillon" in pages["ar"]
