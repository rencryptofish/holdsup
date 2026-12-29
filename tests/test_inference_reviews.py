"""An observation, an objection, and a successful defeat are distinct."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from holdsup import (
    Analyzer,
    CausalReview,
    Review,
    analyze,
    audit_review,
    bind_review,
    check_causal,
    render_text,
)

PASS = {
    "relevance": "pass",
    "sufficiency": "pass",
    "warrant": "pass",
    "reason": "Plausible demand.",
}
STAMP = {"evaluator": "Example analyst", "reviewed_on": "2025-06-25"}


def library_attack():
    arg = {
        "thesis": "extend",
        "claims": {
            "crowd": {"proposition": "The library was full."},
            "extend": {"proposition": "We should extend the trial."},
            "paint": {"proposition": "The lobby was repainted."},
        },
        "steps": {
            "renew": {
                "premises": ["crowd"],
                "conclusion": "extend",
                "warrant": "Strong demand warrants a further trial.",
            }
        },
        "objections": {
            "attack": {
                "by": "paint",
                "target": "renew",
                "kind": "undercut",
                "reason": "The extractor thinks paint matters.",
            }
        },
    }
    rev = {
        "evidence": [
            {"claim": name, "stance": "supports", "id": f"log_{name}", "source": "Log"}
            for name in ("crowd", "paint")
        ],
        "assessments": {"renew": PASS},
    }
    return arg, rev


def ruling(relevance="pass", targeting="pass"):
    return {
        **STAMP,
        "relevance": relevance,
        "targeting": targeting,
        "reason": "Review of novelty.",
    }


def test_extractor_explanation_is_not_a_review_and_the_ruling_can_change_the_outcome():
    arg, rev = library_attack()
    engine = Analyzer(arg, bind_review(arg, rev))
    result = engine.evaluate()
    assert result.verdict == "unsupported"
    assert result.objections["attack"].decision.status == "unreviewed"
    assert "attack" in {q.target for q in result.next_questions}
    assert "unreviewed" in render_text(result)
    strict = Analyzer(arg, rev, options={"require": ["objections"]})
    report = strict.evaluate()
    assert report.verdict == "supported"
    assert report.objections["attack"].status == "inactive"
    assert not report.objections["attack"].decision.enabled
    assert strict.robust().coverage == "every"
    for model in (engine, strict):
        assessment = model.inspect()
        probe = assessment.robustness.objections
        assert probe.complete and probe.coverage == "some"
        assert probe.witnesses["out"].active == ["attack"]
        assert probe.witnesses["in"].withheld == ["attack"]
        assert assessment.soundness.unreviewed_objections == ["attack"]


@pytest.mark.parametrize(
    ("relevance", "targeting", "status", "verdict"),
    [
        ("pass", "pass", "approved", "unsupported"),
        ("fail", "pass", "rejected", "supported"),
        ("pass", "fail", "rejected", "supported"),
        ("open", "pass", "open", "supported"),
    ],
)
def test_both_parts_of_an_attack_require_review(relevance, targeting, status, verdict):
    arg, rev = library_attack()
    rev["objection_reviews"] = {"attack": ruling(relevance, targeting)}
    for options in ({}, {"require": ["objections"]}):
        result = analyze(arg, bind_review(arg, rev), options=options)
        assert result.verdict == verdict
        assert result.objections["attack"].decision.status == status
        assert result.objections["attack"].decision.review.evaluator == STAMP["evaluator"]
        assert (result.objections["attack"].status == "active") == (status == "approved")


def test_objection_receipt_tracks_ruling_target_timing_and_attack_reason():
    arg, rev = library_attack()
    rev["objection_reviews"] = {"attack": ruling()}
    bound = bind_review(arg, rev)
    before = analyze(arg, bound, as_of="2025-06-24")
    assert before.objections["attack"].decision.status == "unavailable"
    assert before.verdict == "supported"
    assert analyze(arg, bound, as_of="2025-06-25").verdict == "unsupported"
    for field in ("reason", "proposition", "warrant", "judgment"):
        graph, review = deepcopy(arg), deepcopy(bound)
        if field == "reason":
            graph["objections"]["attack"]["reason"] = "Different reason."
        elif field == "proposition":
            graph["claims"]["crowd"]["proposition"] = "The library was empty."
        elif field == "warrant":
            graph["steps"]["renew"]["warrant"] = "Different warrant."
        else:
            review.objection_reviews["attack"].reason = "Changed evaluation."
        stale = audit_review(graph, review)
        assert {"objection:attack", "ruling:attack"} <= stale.stale.keys()
        assert "extend" in stale.affected_claims
        assert "attack" not in analyze(graph, review).objections
    del arg["objections"]["attack"]
    assert analyze(arg, bound).context.review_status == "stale"
    with pytest.raises(ValueError, match="unknown objection"):
        analyze(arg, rev)


def test_inference_backed_attack_still_requires_its_own_inference_to_hold():
    arg, rev = library_attack()
    arg["claims"]["unusual"] = {
        "proposition": "The crowd was exceptional.",
        "origin": "reconstructed",
    }
    arg["steps"]["explain"] = {
        "premises": ["paint"],
        "conclusion": "unusual",
        "warrant": "Fresh paint drew a crowd.",
    }
    arg["objections"]["attack"].update(by="unusual", via="explain")
    rev["evidence"].append(
        {"claim": "unusual", "source": "Other evidence", "stance": "supports"}
    )
    opts = {"require": ["objections"]}
    result = analyze(arg, rev, options=opts)
    assert result.verdict == "supported"
    assert result.objections["attack"].decision.status == "via"
    rev["assessments"]["explain"] = PASS
    assert analyze(arg, rev, options=opts).verdict == "unsupported"
    rev["objection_reviews"] = {"attack": ruling("fail")}
    assert analyze(arg, rev, options=opts).verdict == "supported"


def test_joint_objection_variants_cover_cycles_and_preserve_grounded_semantics():
    graph = {
        "claims": {"p": {"proposition": "P."}, "q": {"proposition": "Q."}},
        "thesis": "p",
        "objections": {
            "a": {"kind": "rebut", "by": "p", "target": "q"},
            "b": {"kind": "rebut", "by": "q", "target": "p"},
        },
    }
    review = {
        "evidence": [
            {"claim": key, "source": "Report", "stance": "supports"} for key in ("p", "q")
        ]
    }
    probe = Analyzer(graph, review).inspect().robustness.objections
    assert set(probe.witnesses) == {"in", "out", "undecided"}
    assert probe.witnesses["undecided"].admitted == ["a", "b"]
    for label, witness in probe.witnesses.items():
        replay = {
            **review,
            "objection_reviews": {
                k: ruling("pass" if k in witness.admitted else "fail") for k in ("a", "b")
            },
        }
        assert analyze(graph, replay).claims["p"].label == label


def cause():
    graph, rev = library_attack()
    graph["objections"] = {}
    graph["steps"]["renew"]["scheme"] = "CORRELATION_TO_CAUSE"
    graph["claims"]["extend"] = {
        "kind": "causal",
        "proposition": "The May program caused the April increase.",
    }
    return graph, rev


def specialist(**overrides):
    return {
        **STAMP,
        "reason": "Analyst reviewed the proposed timing.",
        "result": check_causal(
            {"treatment": "program", "outcome": "visits", "temporal_order": "reversed"}
        ),
        **overrides,
    }


def test_temporal_conflict_vetoes_manual_endorsement_until_explicit_override():
    arg, rev = cause()
    base = analyze(arg, rev)
    assert base.steps["renew"].inference.causal_status == "missing"
    assert any(q.target == "renew" and "precede" in q.text for q in base.next_questions)
    strict = Analyzer(arg, rev, options={"require": ["causal"]})
    assert strict.evaluate().verdict == "unsupported"
    with pytest.raises(ValueError, match="cannot grant"):
        strict.evaluate(assume=["renew"])
    rev["causal_checks"] = {"renew": specialist()}
    result = analyze(arg, bind_review(arg, rev))
    assert result.verdict == "unsupported"
    assert result.steps["renew"].local == "rejected"
    assert result.steps["renew"].inference.causal_status == "conflict"
    assert "temporal_conflict" in render_text(result)
    with pytest.raises(ValueError, match="cannot grant"):
        analyze(arg, rev, assume=["renew"])
    rev["causal_checks"]["renew"].update(
        decision="override", reason="The calendar entries were reversed in the first export."
    )
    revised = analyze(arg, bind_review(arg, rev), options={"require": ["causal"]})
    assert revised.verdict == "supported"
    assert revised.steps["renew"].inference.causal_status == "overridden"
    assert any("causal_override" in w for w in revised.warnings)
    rev["assessments"] = {}
    assert analyze(arg, rev).verdict == "unsupported"


def test_recorded_estimate_is_conditional_on_design_direction_and_a_human_decision():
    arg, rev = cause()
    check = {
        "treatment": "program",
        "outcome": "visits",
        "temporal_order": "precedes",
        "comparison": "matched cities",
        "data_source": "Synthetic survey",
        "alternatives": ["holiday"],
        "assumptions": ["no omitted confounders"],
    }
    estimand = SimpleNamespace(
        treatment_variable=["program"],
        outcome_variable=["visits"],
        estimands={"backdoor": True},
        get_backdoor_variables=lambda: ["holiday"],
    )
    model = SimpleNamespace(
        identify_effect=lambda **kwargs: estimand,
        estimate_effect=lambda *args, **kwargs: SimpleNamespace(value=0.3),
    )
    result = check_causal(check, model=model)
    entry = specialist(result=result, expected="increase")
    rev["causal_checks"] = {"renew": entry}
    assert analyze(arg, rev).steps["renew"].inference.causal_status == "open"
    entry["decision"] = "supports"
    bound = bind_review(arg, rev)
    after = analyze(arg, bound, options={"require": ["causal"]})
    assert after.verdict == "supported"
    assert after.steps["renew"].inference.causal.result.adjustment == ["holiday"]
    entry["expected"] = "decrease"
    with pytest.raises(ValueError, match="direction"):
        Review.model_validate(rev)
    entry["decision"] = "unresolved"
    assert analyze(arg, rev).steps["renew"].local == "rejected"
    with pytest.raises(ValueError, match="temporal_conflict"):
        CausalReview.model_validate(
            specialist(
                result={**result.model_dump(), "check": {**check, "temporal_order": "reversed"}}
            )
        )


def test_causal_review_depends_on_live_findings_dates_and_revisions():
    arg, rev = cause()
    rev["causal_checks"] = {"renew": specialist(decision="override", findings=["log_paint"])}
    bound = bind_review(arg, rev)
    assert analyze(arg, bound).verdict == "supported"
    for opts in ({"withdraw_findings": ["log_paint"]}, {"as_of": "2025-06-24"}):
        report = analyze(arg, bound, options=opts)
        assert report.verdict == "unsupported"
        assert report.steps["renew"].inference.causal_status == "unavailable"
    bound.evidence[1].source = "Revised"
    stale = audit_review(arg, bound)
    assert {"assessment:renew", "causal:renew", "finding:log_paint"} <= stale.stale.keys()
    assert analyze(arg, bound).verdict == "unsupported"
    rev["causal_checks"]["renew"]["findings"] = ["unknown"]
    with pytest.raises(ValueError, match="unknown evidence"):
        analyze(arg, rev)


def test_missing_warrant_is_visible_and_a_strict_withholding_cannot_be_granted():
    graph, rev = library_attack()
    graph["objections"] = {}
    del graph["steps"]["renew"]["warrant"]
    assert analyze(graph, rev).verdict == "supported"
    engine = Analyzer(graph, rev, options={"require": ["warrants"]})
    result = engine.evaluate()
    assert result.verdict == "unsupported"
    assert result.steps["renew"].inference.issues[0].code == "implicit_warrant"
    assert "renew" not in result.sensitivity.candidates
    with pytest.raises(ValueError, match="cannot grant"):
        engine.robust(candidates=["renew"])


@pytest.mark.parametrize("edit", ["reason", "remove", "retarget"])
def test_mutating_an_upheld_challenge_never_reinstates_dependent_evidence(edit):
    arg, rev = cause()
    rev["causal_checks"] = {"renew": specialist(decision="override", findings=["log_paint"])}
    rev["challenges"] = {
        "dispute": {"finding": "log_paint", "ruling": "upheld", "reason": "Wrong log."}
    }
    bound = bind_review(arg, rev)
    assert analyze(arg, bound).verdict == "unsupported"
    if edit == "reason":
        bound.challenges["dispute"].reason = "Changed after binding"
    elif edit == "retarget":
        bound.challenges["dispute"].finding = "log_crowd"
    else:
        del bound.challenges["dispute"]
    result = analyze(arg, bound)
    assert result.verdict == "unsupported"
    audit = result.audit.revisions
    assert {"challenge:dispute", "finding:log_paint", "causal:renew"} <= audit.stale.keys()
    assert ("finding:log_crowd" in audit.stale) == (edit == "retarget")
    assert {"paint", "extend"} <= set(audit.affected_claims)
    assert "challenge:dispute" in audit.stale["causal:renew"]


def test_external_ruling_and_causal_assessments_stay_out_of_the_author_view():
    arg, rev = library_attack()
    author = {"view": "as_argued"}
    expected = analyze(arg, rev, options=author)
    rev["objection_reviews"] = {"attack": {**ruling("fail"), "layer": "external"}}
    report = analyze(arg, rev, options=author)
    assert report.verdict == expected.verdict == "unsupported"
    assert report.objections["attack"].decision.status == "unreviewed"
    assert "ruling:attack" in report.audit.out_of_view
    assert analyze(arg, rev).verdict == "supported"

    arg, rev = cause()
    rev["causal_checks"] = {"renew": specialist(layer="external")}
    report = analyze(arg, rev, options=author)
    assert report.verdict == "supported"
    assert report.steps["renew"].inference.causal_status == "missing"
    assert "causal:renew" in report.audit.out_of_view
    assert analyze(arg, rev).verdict == "unsupported"


@pytest.mark.parametrize(
    "scheme", ["CAUSE_TO_EFFECT ", " cause  to effect", "Cause--To\tEffect"]
)
def test_causal_labels_cannot_be_evaded_by_whitespace(scheme):
    arg, rev = library_attack()
    arg["objections"] = {}
    arg["steps"]["renew"]["scheme"] = scheme
    assert analyze(arg, rev, options={"require": ["causal"]}).verdict == "unsupported"
    arg["steps"]["renew"]["scheme"] = "general"
    arg["claims"]["extend"]["kind"] = "CAUSAL  "
    assert analyze(arg, rev, options={"require": ["causal"]}).verdict == "unsupported"


def test_unresolved_meaning_is_distinct_from_an_inapplicable_dimension():
    arg, rev = library_attack()
    arg["objections"] = {}
    arg["claims"]["crowd"]["meaning"] = {"population": "attendees"}
    assert analyze(arg, rev, options={"require": ["warrants"]}).verdict == "supported"
    arg["claims"]["extend"]["meaning"] = {"unresolved": ["population"]}
    report = analyze(arg, rev, options={"require": ["warrants"]})
    assert report.verdict == "unsupported"
    assert report.steps["renew"].inference.issues[0].code == "unresolved_meaning"


def test_invalid_grants_dates_and_linked_finding_dates_cannot_receive_a_new_binding():
    arg, rev = cause()
    rev["causal_checks"] = {"renew": specialist()}
    rev["assumptions"] = ["renew"]
    with pytest.raises(ValueError, match="cannot grant"):
        bind_review(arg, rev)
    del rev["assumptions"]
    with pytest.raises(ValueError, match="predates"):
        bind_review(arg, rev, reviewed_on="2025-06-24")
    rev["evidence"][1]["reviewed_on"] = "2026-06-25"
    rev["causal_checks"]["renew"].update(findings=["log_paint"], decision="override")
    with pytest.raises(ValueError, match="predates its finding"):
        bind_review(arg, rev, reviewed_on="2026-06-26")
    rev["causal_checks"]["renew"]["reviewed_on"] = "2026-06-25"
    assert bind_review(arg, rev, reviewed_on="2026-06-25").binding.reviewed_on == "2026-06-25"


def test_an_incomplete_proof_for_a_rejected_objection_cannot_poison_robustness():
    arg, rev = library_attack()
    arg["claims"]["hidden"] = {"proposition": "No bearing on the outcome."}
    arg["steps"]["fault"] = {
        "premises": ["hidden"],
        "conclusion": "paint",
        "force": "necessary",
    }
    names = [f"{c}{n}" for n in range(7) for c in "ab"]
    rev["checks"] = {
        "fault": {
            "symbols": dict.fromkeys(["r", *names], "bool"),
            "domain": names,
            "premises": {"hidden": "r"},
            "conclusion": "r and (" + " or ".join(f"(a{i} and b{i})" for i in range(7)) + ")",
        }
    }
    rev["objection_reviews"] = {"attack": ruling("fail")}
    engine = Analyzer(arg, rev, options={"require": ["domain"]})
    assert not engine.evaluate().steps["fault"].logic.domain_audit.complete
    assert engine.robust().coverage == "every"
    assert engine.inspect().robustness.objections.complete
    rev["objection_reviews"] = {"attack": ruling("open")}
    pending = Analyzer(arg, rev, options={"require": ["domain"]})
    assert pending.robust().coverage == "every"
    assert not pending.inspect().robustness.objections.complete


def test_substantive_warrant_condition_needs_an_explicit_basis():
    arg, rev = library_attack()
    arg["objections"] = {}
    arg["steps"]["renew"]["warrant"] = "Renew the pilot provided that visitors return."
    options = {"require": ["warrants"]}
    report = analyze(arg, rev, options=options)
    assert report.steps["renew"].inference.warrant_conditions == [
        "provided that visitors return"
    ]
    assert report.verdict == "unsupported"
    assert "provided that visitors return" in render_text(report)
    arg["claims"]["returning"] = {
        "origin": "reconstructed",
        "proposition": "Visitors will return.",
    }
    arg["steps"]["renew"]["premises"].append("returning")
    rev["assessments"]["renew"] = {**PASS, "warrant_basis": ["returning"]}
    assert analyze(arg, rev, options=options).verdict == "unsupported"
    conditional = analyze(arg, rev, options=options, assume=["returning"])
    assert conditional.verdict == "conditional"
    assert conditional.steps["renew"].inference.warrant_basis == ["returning"]
    rev["assessments"]["renew"]["warrant_basis"] = ["paint"]
    with pytest.raises(ValueError, match="warrant basis"):
        analyze(arg, rev, options=options)


def test_general_scheme_cannot_hide_direct_causal_wording_but_attribution_is_separate():
    arg, rev = cause()
    arg["steps"]["renew"]["scheme"] = "GENERAL"
    del arg["claims"]["extend"]["kind"]
    options = {"require": ["causal"]}
    assert analyze(arg, rev, options=options).verdict == "unsupported"
    arg["claims"]["extend"]["proposition"] = (
        "The city claimed the May program caused the April increase."
    )
    assert (
        analyze(arg, rev, options=options).steps["renew"].inference.causal_status
        == "not_applicable"
    )
