from itertools import product

import pytest

from holdsup import Analyzer, Argument, Report, Review, Step, analyze, questions_for


def facts(*ids):
    return [{"claim": key, "stance": "supports", "source": f"source-{key}"} for key in ids]


def test_library_reproduction(library):
    doc, review = library
    original = Argument.model_validate(doc)
    engine = Analyzer(original, Review.model_validate(review))
    report = engine.evaluate()
    assert report.verdict == "unsupported"
    assert report.claims["sundays"].evidence_status == "supported"
    assert report.steps["scope"].logic.status == "counterexample"
    assert report.claims["total"].status == "unsupported"
    assert report.sensitivity.minimal_assumptions == [["access"], ["attribution", "total"]]
    assert report.next_questions[0].target == "access"
    assert Report.from_json(report.model_dump_json()) == report
    for access, total, cause in product([False, True], repeat=3):
        grants = [
            key
            for key, on in (
                ("access", access),
                ("total", total),
                ("attribution", cause),
            )
            if on
        ]
        scenario = engine.evaluate(assume=grants)
        assert scenario.claims["keep"].supporting_steps == (
            (["usage"] if total and cause else []) + (["inclusion"] if access else [])
        )
        assert scenario.verdict == (
            "conditional" if access or (total and cause) else "unsupported"
        )
        assert scenario.steps["scope"].local == "rejected"
        assert scenario.without_assumptions == "out"
    assert report == engine.evaluate()
    assert original == Argument.model_validate(doc)


def test_necessary_step_cannot_be_granted(library):
    doc, review = library
    with pytest.raises(ValueError, match="cannot grant"):
        analyze(doc, review, assume=["scope"])
    with pytest.raises(ValueError, match="cannot grant"):
        analyze(doc, assume=["scope"])
    assert analyze(doc).steps["scope"].local == "open"


def test_entailed_still_needs_premises(library):
    doc, review = library
    doc["claims"]["steady"] = {
        "proposition": "Other days held steady.",
        "origin": "reconstructed",
    }
    doc["steps"]["scope"]["premises"].append("steady")
    review["checks"]["scope"]["premises"]["steady"] = "other_before == other_after"
    result = analyze(doc, review)
    assert result.steps["scope"].logic.status == "entailed"
    assert result.steps["scope"].missing_inputs == ["steady"]
    assert result.claims["total"].label == "out"
    assert analyze(doc, review, assume=["steady"]).claims["total"].status == "conditional"
    assert analyze(doc, review, assume=["steady"]).claims["caused"].status == "unsupported"


def test_unreviewed_claims_and_steps_never_count(simple):
    r = analyze(simple)
    assert r.verdict == "unsupported"
    assert r.sensitivity.minimal_assumptions == [["c", "other"], ["a", "b", "joint"]]
    r = analyze(simple, {"evidence": facts("a", "b", "c")})
    assert r.verdict == "unsupported"
    assert r.steps["joint"].status == "open"
    assert r.sensitivity.minimal_assumptions == [["joint"], ["other"]]


def test_flat_claims_need_explicit_reasoning_links(simple):
    simple["steps"] = {}
    result = analyze(simple, {"evidence": facts("a", "b", "c")})
    assert result.verdict == "unsupported"
    assert result.next_questions[0].target == "t"
    assert len(result.warnings) == 1
    assert "no path to the thesis" in result.warnings[0]
    assert "a, b, c" in result.warnings[0]


def test_formal_restatement_warning_reaches_the_report(library):
    doc, review = library
    check = review["checks"]["scope"]
    check["premises"]["sundays"] = check["conclusion"]
    result = analyze(doc, review)
    assert result.steps["scope"].logic.status == "entailed"
    assert any("scope" in w and "repeat the conclusion" in w for w in result.warnings)


def test_linked_inputs_and_alternatives(simple, approval):
    review = {
        "evidence": facts("a", "c"),
        "assessments": {"joint": approval, "other": approval},
    }
    result = analyze(simple, review)
    assert result.verdict == "supported"
    assert result.steps["joint"].missing_inputs == ["b"]
    assert result.claims["t"].supporting_steps == ["other"]
    assert result.sensitivity.pivotal_withdrawals == {"c": "out", "other": "out"}
    both = analyze(simple, review, assume=["b"])
    assert both.verdict == "supported"  # independent route holds without b
    assert both.steps["joint"].status == "conditional"
    assert both.sensitivity.pivotal_withdrawals == {}
    assert both.sensitivity.minimal_assumptions == [[]]


def test_backing_required_for_warrant(simple):
    simple["steps"]["joint"].update(backing=["c"], warrant="The poll reflects all residents.")
    result = analyze(simple, assume=["a", "b", "joint"])
    assert result.steps["joint"].missing_inputs == ["c"]
    assert result.verdict == "unsupported"
    assert analyze(simple, assume=["a", "b", "c", "joint"]).verdict == "conditional"


def test_disagreement_repetition_and_insufficient_evidence(simple, approval):
    opposing = {"claim": "c", "stance": "contradicts", "source": "study"}
    repeated = [
        {"claim": "a", "source": "copy1", "origin": "survey", "stance": "supports"},
        {"claim": "a", "source": "copy2", "origin": "survey", "stance": "supports"},
    ]
    review = {
        "evidence": [
            *repeated,
            opposing,
            *facts("c"),
            {"claim": "b", "stance": "insufficient", "source": "budget report"},
        ],
        "assessments": {"other": approval},
    }
    r = analyze(simple, review)
    assert r.claims["a"].status == "supported"
    assert len(r.warnings) == 1
    assert r.claims["b"].evidence_status == "insufficient"
    assert r.claims["c"].status == "conflicting"
    assert r.verdict == "unsupported"
    with pytest.raises(ValueError, match="cannot grant"):
        analyze(simple, review, assume=["c"])
    assert analyze(simple, {"evidence": [opposing]}).claims["c"].status == "contradicted"


def test_negative_evidence_conflicts_with_derived_support(simple, approval):
    review = {
        "evidence": [*facts("c"), {"claim": "t", "stance": "contradicts", "source": "e"}],
        "assessments": {"other": approval},
    }
    r = analyze(simple, review)
    assert r.claims["t"].evidence_status == "contradicted"
    assert r.steps["other"].label == "in"
    assert r.verdict == "conflicting"
    assert r.claims["t"].supporting_steps == []


@pytest.mark.parametrize("dimension", ["warrant", "relevance", "sufficiency"])
def test_a_failed_or_open_dimension_stops_support(simple, approval, dimension):
    review = {"evidence": facts("c"), "assessments": {"other": {**approval, dimension: "fail"}}}
    assert analyze(simple, review).steps["other"].local == "rejected"
    with pytest.raises(ValueError, match="cannot grant"):
        analyze(simple, review, assume=["other"])
    review["assessments"]["other"][dimension] = "open"
    assert analyze(simple, review).verdict == "unsupported"
    assert analyze(simple, review, assume=["other"]).verdict == "conditional"


def test_undermining_targets_only_direct_support(simple):
    simple["claims"]["x"] = {"proposition": "The primary source is unreliable."}
    simple["steps"]["independent"] = {"premises": ["a"], "conclusion": "c"}
    simple["objections"] = {"o": {"by": "x", "kind": "undermine", "target": "c"}}
    engine = Analyzer(simple, {"evidence": facts("x", "a", "c")})
    attacked = engine.evaluate(assume=["other"])
    assert attacked.claims["c"].status == "defeated"
    assert attacked.claims["c"].direct_basis == "none"
    recovered = engine.evaluate(assume=["other", "independent"])
    assert recovered.claims["c"].supporting_steps == ["independent"]
    assert recovered.verdict == "conditional"
    assert recovered.objections["o"].status == "active"


def test_rebut_and_counterattack(simple):
    simple["objections"] = {
        "r": {"by": "a", "kind": "rebut", "target": "t"},
        "defense": {"by": "b", "kind": "rebut", "target": "a"},
    }
    engine = Analyzer(simple, {"evidence": facts("c", "a")})
    r = engine.evaluate(assume=["other"])
    assert r.verdict == "defeated"
    assert r.sensitivity.pivotal_withdrawals == {"a": "in"}
    assert r.sensitivity.minimal_assumptions == [["b"]]
    r = engine.evaluate(assume=["other", "b"])
    assert r.verdict == "conditional"
    assert r.objections["r"].status == "inactive"


def test_undercut_does_not_reverse_conclusion(simple):
    simple["objections"] = {"o": {"by": "a", "kind": "undercut", "target": "other"}}
    r = analyze(simple, assume=["a", "c", "other"])
    assert r.steps["other"].status == "defeated"
    assert r.verdict == "unsupported"
    assert r.claims["c"].status == "conditional"
    assert analyze(simple, assume=["other", "joint", "a", "b", "c"]).verdict == "conditional"


def test_mutual_attack_propagates_undecided(simple, approval):
    simple["objections"] = {
        "one": {"by": "a", "kind": "rebut", "target": "c"},
        "two": {"by": "c", "kind": "rebut", "target": "a"},
    }
    review = {"evidence": facts("a", "c"), "assessments": {"other": approval}}
    r = analyze(simple, review)
    assert r.verdict == "undecided"
    assert r.steps["other"].status == "undecided"
    assert r.objections["one"].status == "undecided"
    assert r.claims["c"].status == "undecided"


def test_withdrawing_an_undecided_basis_can_restore_support(simple, approval):
    simple["objections"] = {
        "one": {"by": "a", "kind": "undermine", "target": "c"},
        "two": {"by": "c", "kind": "undermine", "target": "a"},
    }
    r = analyze(simple, {"evidence": facts("a", "c"), "assessments": {"other": approval}})
    assert r.verdict == "undecided"
    assert r.sensitivity.pivotal_withdrawals == {"a": "in"}


def test_minimal_search_is_bounded_and_accounts_for_attacks(simple):
    simple["objections"] = {"o": {"by": "a", "kind": "undercut", "target": "other"}}
    assert analyze(simple).sensitivity.minimal_assumptions == [
        ["c", "other"],
        ["a", "b", "joint"],
    ]
    assert analyze(simple, assume=["a", "c", "other"]).verdict == "unsupported"
    assert analyze(simple, candidates=["c"]).sensitivity.minimal_assumptions == []
    for i in range(12):
        simple["claims"][str(i)] = {"proposition": str(i)}
        simple["steps"]["joint"]["premises"].append(str(i))
    r = analyze(simple)
    assert r.sensitivity.complete
    assert r.sensitivity.minimal_assumptions == [
        ["c", "other"],
        sorted(["a", "b", "joint", *map(str, range(12))]),
    ]
    assert analyze(simple, candidates=["c", "other"]).sensitivity.minimal_assumptions == [
        ["c", "other"]
    ]
    assert analyze(simple, explore=False).sensitivity is None
    with pytest.raises(ValueError, match="exploration"):
        analyze(simple, explore=False, candidates=["a"])


def test_questions_keep_custom_question_and_general_fallback():
    q = questions_for(
        Step(premises=["p"], conclusion="c", question="Who benefits?", scheme="custom")
    )
    assert q[0] == "Who benefits?"
    assert any("premises" in item for item in q)
    assert any(
        "expertise" in item
        for item in questions_for(Step(premises=["p"], conclusion="c", scheme="expert opinion"))
    )


def test_long_chain_has_no_recursion_and_skips_quadratic_search():
    n = 1400
    doc = {
        "thesis": f"c{n}",
        "claims": {f"c{i}": {"proposition": str(i)} for i in range(n + 1)},
        "steps": {
            f"s{i}": {"premises": [f"c{i}"], "conclusion": f"c{i + 1}"} for i in range(n)
        },
    }
    report = analyze(doc, assume=["c0", *doc["steps"]])
    assert report.verdict == "conditional"
    assert report.sensitivity.pivotal_withdrawals is None
    assert report.sensitivity.skipped == ["Single-input withdrawal search too large."]
