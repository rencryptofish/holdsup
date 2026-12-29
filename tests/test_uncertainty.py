import json
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree

import pytest

from holdsup import Analyzer
from holdsup.decisions import evaluate_decision
from holdsup.forecasts import calibration_svg, score_forecasts
from holdsup.planning import plan_checks
from holdsup.uncertainty import probability_bounds


def query(name):
    path = Path(__file__).resolve().parents[1] / "examples" / "queries" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("target", "low", "point"),
    [("agi_2027", "2/5", "64/125"), ("super_2030", "0", "4096/15625")],
)
def test_sharp_bounds_preserve_all_marginals(case, target, low, point):
    e = Analyzer(*case("trajectory"))
    spec = query("population")
    spec["target"] = target
    result = probability_bounds(e, spec)
    assert result.status == "bounded" and result.complete and result.worlds == 64
    assert (result.lower, result.upper, result.independent) == (low, "4/5", point)
    assert result.distinguishing_measurements
    for expected, dist in [
        (result.lower, result.lower_distribution),
        (result.upper, result.upper_distribution),
    ]:
        for atom in dist:
            assert atom.scenario.replay(e).claims[target].label == atom.scenario.label
        assert sum(Fraction(a.probability) for a in dist) == 1
        assert sum(
            Fraction(a.probability) for a in dist if a.scenario.label == "in"
        ) == Fraction(expected)
        for k in spec["candidates"]:
            assert sum(Fraction(a.probability) for a in dist if k in a.scenario.on) == Fraction(
                4, 5
            )
    spec["independent"] = False
    assert probability_bounds(e, spec).independent is None


def test_shared_cause_conditioning_conflicts_and_impossible_product(simple, approval):
    e = Analyzer(simple, {"assessments": {"joint": approval}})
    spec = dict(
        population="toy",
        candidates=["a", "b"],
        marginals={"a": "0.8", "b": "0.8"},
        independent=True,
    )
    r = probability_bounds(e, spec)
    assert (r.lower, r.upper, r.independent) == ("3/5", "4/5", "16/25")
    spec["constraints"] = {
        "shared": {
            "event": {"on": ["a"]},
            "given": {"on": ["b"]},
            "minimum_given": "1/2",
            "probability": "1",
            "rationale": "a and b use the same observation.",
        }
    }
    r = probability_bounds(e, spec)
    assert r.lower == r.upper == "4/5" and r.independent is None
    assert r.independent_conflicts == ["constraint:shared"]
    spec["constraints"]["shared"]["probability"] = "1/4"
    r = probability_bounds(e, spec)
    assert r.status == "inconsistent" and "constraint:shared" in r.conflicts
    assert r.lower is None and r.upper is None
    spec["constraints"] = {}
    spec["clauses"] = [{"on": ["a"], "off": ["b"]}]
    r = probability_bounds(e, spec)
    assert r.independent_conflicts and r.lower == r.upper == "4/5"
    spec["clauses"] = [{"on": ["a"]}, {"off": ["a"]}]
    assert probability_bounds(e, spec).status == "inconsistent"


def test_ranges_world_limits_and_incomplete_search(simple, approval):
    e = Analyzer(simple, {"assessments": {"other": approval}})
    s = {
        "population": "toy",
        "candidates": ["a", "b", "c"],
        "marginals": {"c": {"lower": "0.3", "upper": "1/2"}},
    }
    result = probability_bounds(e, s)
    assert result.lower == "3/10" and result.upper == "1/2"
    s["max_worlds"] = 2
    result = probability_bounds(e, s)
    assert result.status == "too_large" and result.lower is None and not result.complete
    s["clauses"] = [{"on": ["a"]}, {"off": ["b"]}]
    assert probability_bounds(e, s).lower == "3/10"
    for change in (
        dict(independent=True),
        dict(marginals={"z": "0.1"}),
        dict(marginals={}),
        dict(marginals={"c": "-0.1"}),
        dict(marginals={"c": True}),
    ):
        with pytest.raises(ValueError):
            probability_bounds(e, {**s, **change})


def test_scoring_refuses_hindsight_and_matches_baseline():
    spec = query("forecasts")
    r = score_forecasts(spec)
    assert len(r.scored) == 8 and set(r.excluded) == {"month0", "month9"}
    assert r.model.brier == pytest.approx(0.179375) and r.baseline.brier == 0.25
    assert r.brier_improvement == pytest.approx(0.070625)
    assert sum(g.count for g in r.model.calibration) == len(r.scored)
    svg = ElementTree.fromstring(calibration_svg(r))
    assert svg.tag.endswith("svg") and "n=8" in "".join(svg.itertext())
    spec["as_of"] = "2025-01-10"
    assert score_forecasts(spec).model is None
    with pytest.raises(ValueError):
        calibration_svg(score_forecasts(spec))
    with pytest.raises(ValueError, match="register"):
        score_forecasts({**spec, "registered_on": "2025-02-12"})
    row = spec["forecasts"]["month1"]
    row["evidence_cutoff"] = "2025-01-16"
    with pytest.raises(ValueError, match="cutoff"):
        score_forecasts(spec)
    row["evidence_cutoff"] = "2025-01-02"
    row["resolution"]["resolved_on"] = "2025-01-10"
    with pytest.raises(ValueError, match="non-occurrence"):
        score_forecasts(spec)


def test_information_value_and_decision_switch():
    spec = query("decision")
    result = evaluate_decision(spec)
    assert result.prior.best == ["keep"] and result.prior.utility == "1/2"
    threshold = result.thresholds[0]
    assert (threshold.state, threshold.probability, threshold.above) == (
        "need",
        "1/5",
        ["keep"],
    )
    assert result.worthwhile == ["survey"]
    survey, coin = result.tests
    assert survey.information_value == "1" and survey.net_value == "3/4"
    assert survey.responses["unsure"].choice == result.prior
    assert survey.responses["no"].choice.best == ["change"]
    assert coin.net_value == "-1/10" and coin.information_value == "0"
    spec["tests"]["survey"]["feasible"] = False
    assert not evaluate_decision(spec).worthwhile
    spec["tests"]["survey"]["likelihoods"]["need"]["no"] = 0
    with pytest.raises(ValueError, match="sum to one"):
        evaluate_decision(spec)


def test_structural_impacts_are_replayable(case):
    e = Analyzer(*case("trajectory"))
    result = plan_checks(e, query("serial"))
    assert result.shared_inputs["growth"] == ["autonomy", "transfer"]
    assert result.live_objections == ["evaluation_scope"]
    probe = result.checks[0]
    assert probe.changes_target and probe.check.cost == 5
    assert probe.outcomes["favorable"].changed_claims == {
        "fast": "out",
        "serial_limit": "in",
        "super_2030": "out",
    }
    assert probe.outcomes["unfavorable"].label == probe.outcomes["unresolved"].label == "in"
    for b in probe.outcomes.values():
        assert (
            e.evaluate(assume=b.assume, withdraw=b.withdraw).claims[result.target].label
            == b.label
        )
    p = plan_checks(Analyzer(*case("institutions")), target="engagement")
    assert p.withdrawals and p.checks[0].distinguishes_routes


def test_separate_registration_detects_baseline_drift_and_selection():
    spec, registration = query("forecasts"), query("registration")
    assert score_forecasts(spec).registration == "declared"
    result = score_forecasts(spec, registration=registration)
    assert result.registration == "matched"
    for k, v in (("bins", 4), ("baseline_rule", "adjusted")):
        with pytest.raises(ValueError, match="registered"):
            score_forecasts({**spec, k: v}, registration=registration)
    row = spec["forecasts"]["month2"]
    row["baseline"] = 0.9
    with pytest.raises(ValueError, match="baseline"):
        score_forecasts(spec, registration=registration)
    row["baseline"] = "0.5"
    row["event"]["definition"] = "Redefined event."
    with pytest.raises(ValueError, match="event definition"):
        score_forecasts(spec, registration=registration)
    del spec["forecasts"]["month2"]
    with pytest.raises(ValueError, match="IDs"):
        score_forecasts(spec, registration=registration)


def test_conflict_explains_restrictions_alongside_probability_constraints(simple):
    e = Analyzer(simple)
    q = dict(
        candidates=["a", "b"],
        population="toy",
        marginals={"a": "3/4"},
        clauses=[{"on": ["a"]}, {"on": ["b"]}],
    )
    result = probability_bounds(e, q)
    assert result.status == "inconsistent" and set(result.conflicts) == {
        "clause:0",
        "marginal:a",
    }
    q["clauses"].append({"off": ["a"]})
    result = probability_bounds(e, q)
    assert set(result.conflicts) == {"clause:0", "clause:2"}
