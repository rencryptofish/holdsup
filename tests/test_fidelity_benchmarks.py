"""Exercise the benchmark adapters without network access or third-party passages."""

import hashlib
import json
import runpy
from fractions import Fraction
from pathlib import Path
from statistics import mean
from xml.etree import ElementTree

import pytest

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"


def read(name):
    return json.loads((BENCH / name).read_bytes())


def example():
    # Two independent reasons for a policy. A third speaker disputes one.
    return ElementTree.fromstring("""
    <arggraph>
      <edu id="e1">The studio should stay open.</edu>
      <edu id="e2">It pays the rent.</edu>
      <edu id="e3">It trains new artists.</edu>
      <edu id="e4">The rent figures use last year's prices.</edu>
      <edge id="c1" type="seg" src="e1" trg="a1"/>
      <edge id="c2" type="seg" src="e2" trg="a2"/>
      <edge id="c3" type="seg" src="e3" trg="a3"/>
      <edge id="c4" type="seg" src="e4" trg="a4"/>
      <edge id="c5" type="sup" src="a2" trg="a1"/>
      <edge id="c6" type="sup" src="a3" trg="a1"/>
      <edge id="c7" type="und" src="a4" trg="c5"/>
    </arggraph>
    """)


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(BENCH))
    return runpy.run_path(str(BENCH / "fidelity_microtexts.py"))


def test_adapter_order_invariance_and_fixed_intervention_denominators(adapter):
    roots = {"example": example()}

    def run(value):
        return adapter["evaluate"](roots, {"example": value}, "held_out")

    first = run("1 2>1 3>1 4~2")
    second = run("1 4~2 3>1 2>1")
    wrong = run("1 3>1 2>1 4~3")
    combined = run("1 2+3>1 4~3")
    assert first.summary == second.summary and first.summary.score == 1
    assert first.summary.by_kind["single"].total == 12
    assert first.summary.by_kind["joint_loss"].total == 1
    assert first.summary.source_fidelity is None
    assert first.summary.unit_identity.rate == 1
    assert (
        first.summary.probes.total
        == wrong.summary.probes.total
        == combined.summary.probes.total
    )
    assert first.cases["example"].expected == wrong.cases["example"].expected
    assert first.suite_revision == wrong.suite_revision == combined.suite_revision
    assert wrong.summary.score < wrong.summary.verdict_score
    assert wrong.summary.correct_verdict_wrong_path > 0
    assert run(None).summary.missing == ["example"]
    with pytest.raises(ValueError, match="passage IDs"):
        adapter["evaluate"](roots, {"new": "1 2>1"}, "held_out")


@pytest.mark.parametrize(
    "bad",
    ["", 10, "1 2>1 2>3", "1 2>1 3>1 3+4>2", "1 2>1 3>1 4~1", "1 2>3 3~2 4>1", "1 2>9 3>1 4~2"],
)
def test_malformed_moves_never_shrink_or_abort_the_exam(adapter, bad):
    result = adapter["evaluate"]({"sample": example()}, {"sample": bad}, "held_out")
    assert result.summary.invalid == ["sample"]
    assert result.summary.unassessed.count == 13
    assert result.summary.score == 0


def test_relationship_adapter_pins_data_and_no_reference_text_is_required(adapter, tmp_path):
    with pytest.raises(ValueError, match="112 English"):
        adapter["corpus_paths"](tmp_path, "held_out")
    dev = read("microtexts.predictions.json")
    held = read("microtexts.held-out.json")
    assert set(dev) == adapter["DEV_IDS"] and set(dev).isdisjoint(held)
    assert len(dev) == 18 and len(held) == 94
    result = read("fidelity_microtexts.results.json")
    assert result["xml_sha256"] == adapter["XML_SHA256"]
    assert (
        result["submission_sha256"] == hashlib.sha256(adapter["HELD"].read_bytes()).hexdigest()
    )
    scores = result["summary"]
    assert scores["arguments"] == 94 and scores["probes"]["total"] == 2708
    assert scores["score"] < scores["verdict_score"]
    assert (
        scores["probes"]["count"] + scores["correct_verdict_wrong_path"]
        == scores["verdicts"]["count"]
    )
    assert scores["missing"] == scores["invalid"] == []
    assert set(result["per_argument"]) == set(held)
    rows = result["per_argument"].values()
    assert all(0 <= r["passed"] <= r["verdicts"] <= r["total"] for r in rows)
    assert sum(r["total"] for r in rows) == scores["probes"]["total"]
    for field, metric in [("passed", "score"), ("verdicts", "verdict_score")]:
        assert float(mean(Fraction(r[field], r["total"]) for r in rows)) == scores[metric]


def test_fixed_controls_are_current_and_reject_all_reversals():
    module = runpy.run_path(str(BENCH / "fidelity.py"))
    results = module["controls"]()
    assert results == read("fidelity.results.json")
    controls = results["controls"]
    assert controls["reversed"]["passed"] == 0
    assert controls["reversed"]["both_verdicts_correct"] > 0
    assert controls["unchanged"]["decisive_recovered"] == 0
    assert controls["no_objections"]["false_supports"] > 0
    assert controls["split_premises"]["false_supports"] > 0


def test_real_forecast_blind_formula_matches_each_route_with_both_blockers():
    module = runpy.run_path(str(BENCH / "fidelity_forecast.py"))
    model = module["engine"]()
    both = set(module["KEYS"]) - {"data_wall", "serial_limit"}
    for grants in (
        set(),
        both,
        both - {"transfer"},
        both - {"finish"},
        both - {"transfer", "finish"},
        both - {"compress"},
        both | {"data_wall"},
        both | {"serial_limit"},
    ):
        assert module["expected"](grants) == module["observed"](model, grants)
    result = read("fidelity_forecast.results.json")
    assert result["correct_pairs"] == result["single_removals"] + result["minimal_joint_losses"]
    assert result["errors"] == []
