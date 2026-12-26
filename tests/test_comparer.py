import json

import pytest

from openfisca_policy_app import comparer
from openfisca_policy_app.engine import registry
from tests.fake_typical import COUNTRY, MINIMUM_WAGE


@pytest.fixture(scope="module")
def snap():
    return comparer.snapshot(COUNTRY)


def test_snapshot_keys_and_grid(snap):
    assert snap["country"] == COUNTRY.code and snap["year"] == COUNTRY.year(COUNTRY.default_options())
    assert "openfisca-policy-app" in snap["versions"]
    wages = {int(k.split("|")[2]) for k in snap["values"] if k.split("|")[1] == "single"}
    assert wages == {0, *(round(MINIMUM_WAGE * f) for f in comparer.FACTORS)}
    assert all(k.split("|")[0] == "ceq" for k in snap["values"])
    assert all(v == round(v, 2) for v in snap["values"].values())


def test_identical_snapshots_have_no_difference(snap):
    assert comparer.differences(snap, snap) == []
    assert comparer.report(snap, snap).endswith(f"0 difference(s) out of {len(snap['values'])} amounts")


def test_changed_missing_and_tolerance(snap):
    key, other = sorted(snap["values"])[:2]
    after = {**snap, "versions": {**snap["versions"], "openfisca-xx": "2.0"},
             "values": {k: v for k, v in snap["values"].items() if k != other}}
    after["values"][key] = snap["values"][key] + 0.5
    assert comparer.differences(snap, after) == [(key, snap["values"][key], snap["values"][key] + 0.5),
                                                 (other, snap["values"][other], None)]
    assert [k for k, *_ in comparer.differences(snap, after, tolerance=1)] == [other]
    text = comparer.report(snap, after, markdown=True)
    assert "- openfisca-xx: - → 2.0" in text and f"| `{other}` |" in text and "| - |" in text
    assert "… and 1 more" in comparer.report(snap, after, limit=1)


def test_command_line(tmp_path, monkeypatch, capsys, snap):
    monkeypatch.setattr(registry, "load_country", lambda name: COUNTRY)
    before, after = tmp_path / "before.json", tmp_path / "after.json"
    assert comparer.main(["calculer", str(before), "--country", "xx"]) == 0
    assert json.loads(before.read_text())["values"] == snap["values"]
    data = json.loads(before.read_text())
    data["values"][next(iter(data["values"]))] += 1
    after.write_text(json.dumps(data))
    assert comparer.main(["compare", str(before), str(before)]) == 0
    assert comparer.main(["comparer", str(before), str(after), "--max", "5"]) == 1
    assert "1 difference(s)" in capsys.readouterr().out
    monkeypatch.delenv(comparer.COUNTRY_VARIABLE, raising=False)
    with pytest.raises(SystemExit):
        comparer.main(["snapshot", str(before)])
