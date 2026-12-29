import json
import runpy
from pathlib import Path

import jsonschema
import pytest

from holdsup import Analyzer
from holdsup.cli import main
from holdsup.explanations import (
    ExplanationQuery,
    ExplanationResult,
    compare_explanation_readings,
    compare_explanations,
)

HERE = Path(__file__).resolve().parents[1] / "examples" / "investigation"


@pytest.fixture
def investigation():
    return tuple(
        json.loads((HERE / f"{name}.json").read_text(encoding="utf-8"))
        for name in ("argument", "review", "explanations")
    )


def test_shared_evidence_and_ranked_discriminating_tests(investigation):
    arg, review, spec = investigation
    jsonschema.validate(spec, ExplanationQuery.model_json_schema())
    engine = Analyzer(arg, review)
    result = compare_explanations(engine, **spec)
    assert result.status == "underdetermined" and result.compatible == ["event", "regulars"]
    assert result.shared_observations == ["full", "queue"]
    assert result.shared_families == {"library_log": ["full", "queue"]}
    assert result.observations["passes"].state == "conflicting"
    assert result.observations["passes"].findings == ["tally", "survey"]
    assert result.fits["event"].conflicting == ["passes"]
    assert result.fits["event"].matches == ["full", "queue"]
    assert result.fits["regulars"].unresolved == ["repeats"]
    assert result.pairs[0].shared == ["full", "queue"]
    assert result.pairs[0].opposed == result.pairs[0].unresolved == ["passes", "repeats"]
    count, reconcile = result.tests
    assert count.observation == "repeats" and count.within_budget
    assert count.purpose == "measure" and reconcile.purpose == "reconcile"
    assert count.if_present == ["regulars"] and count.if_absent == ["event"]
    assert count.if_unresolved == result.compatible
    assert count.separates == [["event", "regulars"]] and not reconcile.within_budget
    assert ExplanationResult.from_json(result.model_dump_json()).replay(engine) == result
    spec["tests"]["repeats"]["feasible"] = False
    spec["tests"]["passes"]["cost"] = "3/2"
    assert compare_explanations(engine, spec).tests[0].observation == "passes"
    with pytest.raises(ValueError, match="inputs"):
        result.replay(Analyzer(arg))


def test_independent_readings_and_explicit_absence(investigation):
    comparison = runpy.run_path(str(HERE / "compare.py"))["compare"]()
    assert comparison.changed_observations == ["repeats"] and not comparison.changed_claims
    assert comparison.changed_compatibility == ["event", "regulars"]
    assert comparison.results["initial"].compatible == ["event", "regulars"]
    assert comparison.results["full_again"].compatible == ["regulars"]
    absent = comparison.results["seats_free"]
    assert absent.compatible == ["event"]
    assert absent.status == "single_compatible"
    assert absent.fits["regulars"].mismatches == absent.pairs[0].favors_left == ["repeats"]
    assert absent.fits["event"].graph_status == "unsupported"

    arg, review, spec = investigation
    before = Analyzer(arg, review)
    arg["claims"]["repeats"]["proposition"] = "All seats are occupied on a single Sunday."
    after = Analyzer(arg, review)
    result = compare_explanation_readings({"before": before, "after": after}, spec)
    assert result.changed_claims == ["repeats"]
    with pytest.raises(ValueError, match="two readings"):
        compare_explanation_readings({"only": before}, spec)


def test_omissions_are_unconstrained_and_predictions_may_tie(investigation):
    arg, review, spec = investigation
    spec["explanations"]["third"] = {
        "description": "A school group happened to visit at noon.",
        "predictions": {"full": "present"},
    }
    result = compare_explanations(Analyzer(arg, review), spec)
    assert result.fits["third"].unspecified == ["passes", "queue", "repeats"]
    assert result.tests[0].if_present == ["regulars", "third"]
    assert result.tests[0].if_absent == ["event", "third"]
    assert result.tests[0].separates == [["event", "regulars"]]
    assert any("no opposing prediction" in s for s in result.limits)
    spec["explanations"]["third"]["predictions"] = spec["explanations"]["event"]["predictions"]
    result = compare_explanations(Analyzer(arg, review), spec)
    tied = next(p for p in result.pairs if p.left == "event" and p.right == "third")
    assert tied.opposed == [] and tied.missing_prediction == [] and len(tied.shared) == 4


def test_adverse_evidence_can_challenge_both_and_effective_review_controls(investigation):
    arg, review, spec = investigation
    review["evidence"].append({"claim": "repeats", "stance": "supports", "source": "Visit"})
    engine = Analyzer(arg, review, options={"withdraw_findings": ["survey"]})
    result = compare_explanations(engine, spec)
    assert result.status == "none_compatible" and not result.compatible
    assert result.observations["passes"].excluded_findings == {
        "survey": "withdrawn by reviewer"
    }
    assert result.pairs[0].favors_left == ["passes"]
    assert result.pairs[0].favors_right == ["repeats"]
    assert result.fits["event"].mismatches == ["repeats"]
    assert result.fits["regulars"].mismatches == ["passes"]

    strict = compare_explanations(Analyzer(arg, review, options={"strict": True}), spec)
    assert all(o.state == "withheld" for o in strict.observations.values())
    assert all(t.purpose == "verify" for t in strict.tests)
    assert strict.status == "underdetermined"


def test_hypotheses_cannot_supply_their_own_test_results(simple, approval):
    spec = {
        "explanations": {
            "first": {"description": "A", "claim": "a", "predictions": {"t": "present"}},
            "second": {"description": "B", "claim": "b", "predictions": {"t": "absent"}},
        }
    }
    review = {"assessments": {"joint": approval}}
    assumed = compare_explanations(Analyzer(simple, review), {**spec, "assume": ["a", "b"]})
    assert assumed.observations["t"].state == "conditional"
    assert assumed.compatible == ["first", "second"]
    review["evidence"] = [{"stance": "supports", "source": k, "claim": k} for k in ("a", "b")]
    derived = compare_explanations(Analyzer(simple, review), spec)
    assert derived.observations["t"].graph_status == "supported"
    assert derived.observations["t"].state == "derived"
    assert derived.status == "underdetermined"
    review["evidence"].append({"stance": "contradicts", "source": "Record", "claim": "t"})
    conflict = compare_explanations(Analyzer(simple, review), spec)
    assert conflict.observations["t"].state == "conflicting"
    assert conflict.status == "underdetermined"
    spec["explanations"]["first"]["predictions"] = {"a": "present"}
    with pytest.raises(ValueError, match="hypothesis"):
        compare_explanations(Analyzer(simple, review), spec)


def test_rejected_support_and_inconclusive_findings_are_not_negative_observations(
    investigation,
):
    arg, review, spec = investigation
    review["evidence"].append({"claim": "repeats", "stance": "insufficient", "source": "Poll"})
    arg["objections"]["attack"] = {"by": "queue", "target": "full", "kind": "rebut"}
    result = compare_explanations(Analyzer(arg, review), spec)
    assert result.observations["full"].state == "withheld"
    assert result.observations["repeats"].state == "missing"
    assert result.status == "underdetermined"


def test_invalid_comparisons_and_duplicates(investigation):
    arg, review, spec = investigation
    engine = Analyzer(arg, review)
    with pytest.raises(ValueError, match="duplicate JSON"):
        ExplanationQuery.from_json('{"explanations": {}, "explanations": {}}')
    with pytest.raises(ValueError, match="duplicate explanation"):
        ExplanationQuery.model_validate(
            {
                "explanations": {
                    "a": {"description": "First", "predictions": {"full": "present"}},
                    "b": {"description": "First", "predictions": {"full": "present"}},
                }
            }
        )
    for update in [
        {"explanations": {"one": spec["explanations"]["event"]}},
        {"tests": {"other": {"question": "What?"}}},
        {"tests": {"full": {"question": "Occupied?", "cost": -1}}},
        {"assume": ["repeats"], "withdraw": ["repeats"]},
        {"budget": -1},
    ]:
        with pytest.raises(ValueError):
            compare_explanations(engine, {**spec, **update})
    spec["explanations"]["regulars"]["claim"] = "festival"
    with pytest.raises(ValueError, match="distinct"):
        compare_explanations(engine, spec)
    spec["explanations"]["regulars"]["claim"] = "unknown"
    with pytest.raises(ValueError, match="unknown"):
        compare_explanations(engine, spec)


def test_explanation_cli(capsys):
    assert (
        main(
            [
                "explanations",
                str(HERE / "argument.json"),
                "--review",
                str(HERE / "review.json"),
                "--query",
                str(HERE / "explanations.json"),
            ]
        )
        == 0
    )
    result = ExplanationResult.from_json(capsys.readouterr().out)
    assert result.status == "underdetermined"
    assert main(["schema", "explanations"]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == "ExplanationQuery"
