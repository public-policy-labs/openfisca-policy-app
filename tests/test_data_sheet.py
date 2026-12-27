"""« Data » page (LAB-14): identity card of the dataset, from the manifest and the simulation."""

import pytest

from openfisca_policy_app.engine import data_sheet, simulate
from openfisca_policy_app.engine.data_sheet import chain, normalized_manifest
from openfisca_policy_app.shiny import data_page
from openfisca_policy_app.shiny.texts import interface_texts

V1 = {"schema_version": 1, "created_at": "2026-12-20T10:00:00", "git": {"commit": "abcdef1234567", "dirty": False},
      "code_fingerprint": "0123456789abcdef0123", "python": "3.12",
      "sources": {"/home/x/data/ehcvm/s01_me_SEN2021.dta": "f" * 64},
      "files": {"menage.parquet": {"step": "build", "sha256": "a" * 64, "bytes": 2_000_000},
                "individu.parquet": {"step": "build", "sha256": "b" * 64, "bytes": 3_000_000}},
      "counts": {"menage": 7120, "individu": 66000}, "checks": {"weights_positive": True, "unique_ids": False},
      "extra": {"year": 2021}}
FICHE = {"annee": 2021, "cree_le": "2026-12-16", "git": {"commit": "1234567abc", "modifications_non_commitees": True},
         "empreinte_code_builder": "c" * 40, "python": "3.12", "options": {}, "sources": {"/d/enquete.csv": "d" * 64},
         "fichiers": {"menages.parquet": {"etape": "calage", "empreinte": "e" * 64, "octets": 1000}},
         "effectifs": {"menages": {"lignes": 25000}}, "controles": {"poids": True}, "schema": {}}


def test_both_manifest_formats_read_alike():
    v1, fiche = normalized_manifest(V1), normalized_manifest(FICHE)
    assert v1["git"]["commit"] == "abcdef1234567" and fiche["git"] == {"commit": "1234567abc", "dirty": True}
    assert fiche["files"]["menages.parquet"] == {"step": "calage", "bytes": 1000}
    assert fiche["counts"] == {"menages": {"lignes": 25000}} and fiche["extra"]["year"] == 2021
    assert normalized_manifest(None) == {}


def test_chain_names_files_without_paths():
    steps = chain(V1, "20261220-100000_abcdef1", {"openfisca-core": "44.7.1"})
    assert [s["step"] for s in steps] == ["source", "builder", "dataset", "model"]
    assert steps[0]["items"] == [("s01_me_SEN2021.dta", "f" * 12)]
    assert "/home" not in repr(steps)
    builder = dict(steps[1]["items"])
    assert builder["commit"] == "abcdef1" and builder["code_fingerprint"] == "0123456789ab"
    dataset = dict(steps[2]["items"])
    assert dataset["files:build"] == {"count": 2, "bytes": 5_000_000, "names": ["individu.parquet", "menage.parquet"]}
    assert dataset["checks"] == "1/2 ; unique_ids"


def test_chain_marks_a_dirty_builder_and_skips_empty_steps():
    steps = chain(FICHE, None, None)
    assert [s["step"] for s in steps] == ["source", "builder", "dataset"]
    assert dict(steps[1]["items"])["commit"] == "1234567 (+)"
    assert chain(None, None, None) == []


def test_sheet_of_the_fake_country(country):
    result = simulate(country)
    sheet = data_sheet(country, country.default_options(), result, "fr")
    assert sheet["sample"]["households"] == 40 and sheet["sample"]["people"] >= 40
    assert sheet["sample"]["people_represented"] > 0
    assert [c["variable"] for c in sheet["concepts"]] == [c.variable for c in country.income_concepts]
    assert [s["step"] for s in sheet["chain"]] == ["model"]          # no manifest, versions only
    assert result.to_dict()["sample"] == result.sample


def test_sheet_with_a_manifest_and_a_description(country, monkeypatch):
    monkeypatch.setattr(type(country), "data_manifest", lambda self, options: FICHE, raising=False)
    monkeypatch.setattr(type(country), "data_description",
                        lambda self, options, language=None: [("Producteur", "INS")], raising=False)
    sheet = data_sheet(country, country.default_options())
    assert sheet["survey"]["description"] == [("Producteur", "INS")]
    assert sheet["counts"] == {"menages": {"lignes": 25000}} and sheet["sample"] == {}


def test_small_counts_of_the_manifest_are_masked(country, monkeypatch):
    import math
    manifest = dict(V1, counts={"menage": 7120, "age_missing": 3, "over_105": 0, "nested": {"rows": 4}})
    monkeypatch.setattr(type(country), "data_manifest", lambda self, options: manifest, raising=False)
    monkeypatch.setattr(type(country), "min_cell_size", 10)
    counts = data_sheet(country, country.default_options())["counts"]
    assert counts["menage"] == 7120 and counts["over_105"] == 0
    assert math.isnan(counts["age_missing"]) and math.isnan(counts["nested"]["rows"])


def test_broken_manifest_does_not_break_the_page(country, monkeypatch):
    def broken(self, options):
        raise OSError("no fiche")
    monkeypatch.setattr(type(country), "data_manifest", broken, raising=False)
    assert data_sheet(country, country.default_options())["chain"] == []


def test_page_rows_are_translated(country):
    texts = interface_texts(country)

    def t(key, **values):
        return texts.text(key, "fr", **values)
    sheet = {"survey": {"label": "EHCVM 2021", "year": 2021, "description": []},
             "chain": chain(V1, "jeu", None), "sample": {"households": 7120, "people_represented": 1.8e7},
             "counts": {"menages": {"lignes": 25000}}, "concepts": []}
    steps = data_page.chain_rows(sheet, t, "fr")
    assert steps[0][0] == "Fichiers sources de l'enquête"
    files = dict(steps[2][1])["Fichiers de l'étape « build »"]
    assert files.startswith("2 (5,0 Mo)")
    assert data_page.sample_rows(sheet, t, "fr")[0] == ("Ménages de l'échantillon", "7\u202f120")
    assert data_page.count_rows(sheet, "fr") == [("menages : lignes", "25\u202f000")]


def test_app_has_a_data_tab_before_about(country):
    pytest.importorskip("shiny")
    from openfisca_policy_app.shiny.app import create_app

    app = create_app(country, "fr")
    html = str(app.ui["html"]) if isinstance(app.ui, dict) else str(app.ui)
    assert html.index(">Données<") < html.index("À propos")
