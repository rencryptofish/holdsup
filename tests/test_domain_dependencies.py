"""Withholding combinations of domain formulas must expose real countermodels."""

from itertools import combinations, product

import pytest

from holdsup import (
    Analyzer,
    FormalCheck,
    analyze,
    audit_review,
    bind_review,
    check_entailment,
    render_text,
)


def survey():
    argument = {
        "thesis": "town",
        "claims": {
            "sample": {
                "proposition": "60% of respondents favor it.",
                "meaning": {"population": "respondents", "denominator": "respondents"},
            },
            "town": {
                "proposition": "Over half of residents favor it.",
                "meaning": {"population": "residents", "denominator": "residents"},
            },
        },
        "steps": {
            "infer": {"premises": ["sample"], "conclusion": "town", "force": "necessary"}
        },
    }
    check = {
        "symbols": {"r": "real", "t": "real"},
        "domain": ["r >= 0", "r <= 100", "t >= 0", "t <= 100", "r == t"],
        "premises": {"sample": "r == 60"},
        "conclusion": "t > 50",
    }
    return argument, {
        "evidence": [{"claim": "sample", "stance": "supports", "source": "survey"}],
        "checks": {"infer": check},
    }


def classification(formula="r == t", kind="empirical"):
    return {
        "formula": formula,
        "kind": kind,
        "reason": "Assumes the sample is identical to the population.",
        "evaluator": "Example reviewer",
        "reviewed_on": "2026-02-11",
    }


def test_background_equality_is_visible_and_can_be_withheld_without_changing_z3():
    arg, rev = survey()
    report = analyze(arg, rev)
    assert report.verdict == "supported" and report.warnings
    proof = report.steps["infer"].logic
    assert proof.status == "entailed" and proof.core == ["sample"]
    audit = proof.domain_audit
    assert audit.status == "conditional" and audit.complete
    assert audit.unreviewed == [4] and audit.material == [4]
    assert audit.withdrawals[0].formulas == ["r == t"]
    assert audit.counterexample["r"] == "60"
    assert 0 <= float(audit.counterexample["t"]) <= 50
    assert "Removing r == t" in render_text(report)
    engine = Analyzer(arg, rev, options={"require": ["domain"]})
    strict = engine.evaluate()
    assert strict.verdict == "unsupported"
    assert strict.steps["infer"].local == "open"
    assert strict.steps["infer"].logic.status == "entailed"
    assert engine.robust().coverage == "no"
    assert {c.field for c in strict.steps["infer"].inference.scope} == {
        "denominator",
        "population",
    }
    with pytest.raises(ValueError, match="cannot grant"):
        engine.evaluate(assume=["infer"])


def test_redundant_encodings_require_joint_removal_and_have_a_real_witness():
    _, review = survey()
    check = review["checks"]["infer"]
    check["domain"] += ["t == r", "r == t"]
    audit = check_entailment(check).domain_audit
    assert [row.indices for row in audit.withdrawals] == [[4, 5, 6]]
    assert audit.complete and audit.counterexample["r"] != audit.counterexample["t"]
    check["domain_reviews"] = [classification()]
    reviewed = check_entailment(check).domain_audit
    assert reviewed.empirical == [4, 6] and reviewed.unreviewed == [5]
    assert reviewed.status == "conditional"


def test_definition_requires_a_current_dated_classification_and_bound_equations():
    arg, rev = survey()
    check = rev["checks"]["infer"]
    # This is a fixture testing a reviewer's classification. The solver
    # cannot prove the classification itself is justified.
    check["domain_reviews"] = [classification(kind="definition")]
    bound = bind_review(arg, rev)
    options = {"require": ["domain"]}
    before = analyze(arg, bound, options=options, as_of="2026-02-10")
    assert "domain:infer:0" in before.audit.excluded
    assert before.steps["infer"].logic.domain_audit.status == "conditional"
    after = analyze(arg, bound, options=options, as_of="2026-02-11")
    assert after.verdict == "supported"
    assert after.steps["infer"].logic.domain_audit.status == "reviewed"
    bound.checks["infer"].domain_reviews[0].kind = "empirical"
    assert "check:infer" in audit_review(arg, bound).stale
    assert analyze(arg, bound).verdict == "unsupported"
    check["domain_reviews"] = [classification()]
    empirical = analyze(arg, rev, options=options)
    assert empirical.verdict == "unsupported"
    assert empirical.steps["infer"].logic.domain_audit.empirical == [4]


def test_named_bridge_and_scope_change_can_be_reviewed_independently():
    arg, rev = survey()
    arg["claims"]["same"] = {"origin": "reconstructed", "proposition": "The rates match."}
    arg["steps"]["infer"]["premises"].append("same")
    check = rev["checks"]["infer"]
    check["premises"]["same"] = check["domain"].pop()
    options = {"require": ["domain", "warrants"]}
    rev["assumptions"] = ["same"]
    prior = analyze(arg, rev, options=options)
    assert prior.steps["infer"].logic.domain_audit.status == "independent"
    assert prior.verdict == "unsupported"
    rev["assessments"] = {
        "infer": {
            "reason": "Assumes identical rates for these two groups.",
            "scope_reviews": [
                {"field": field, "basis": ["same"], "reason": "Stated as a premise."}
                for field in ("population", "denominator")
            ],
        }
    }
    report = analyze(arg, rev, options=options)
    assert report.verdict == "conditional"
    assert not report.steps["infer"].inference.issues
    assert {c.review.basis[0] for c in report.steps["infer"].inference.scope} == {"same"}
    rev["assessments"]["infer"]["scope_reviews"][0]["basis"] = ["town"]
    with pytest.raises(ValueError, match="input of this step"):
        analyze(arg, rev)


def test_invalid_and_duplicate_background_reviews_rejected():
    _, rev = survey()
    check = rev["checks"]["infer"]
    for reviews in ([classification("t <= 0")], [classification(), classification()]):
        with pytest.raises(ValueError, match="domain reviews"):
            FormalCheck.model_validate({**check, "domain_reviews": reviews})


def test_minimal_withdrawals_match_all_subsets_by_finite_enumeration():
    domain = ["a or b", "implies(a, p)", "implies(b, p)", "p", "a or b"]
    result = check_entailment(
        {
            "symbols": dict.fromkeys(["a", "b", "p", "r"], "bool"),
            "domain": domain,
            "premises": {"observed": "r"},
            "conclusion": "p and r",
        }
    )
    actual = {tuple(group.indices) for group in result.domain_audit.withdrawals}
    expected = set()
    for size in range(len(domain) + 1):
        for cut in combinations(range(len(domain)), size):
            if any(set(known).issubset(cut) for known in expected):
                continue
            for a, b in product([False, True], repeat=2):
                values = [a or b, not a, not b, False, a or b]
                if all(ok or i in cut for i, ok in enumerate(values)):
                    expected.add(cut)
                    break
    assert actual == expected and len(actual) == 3
    for row in result.domain_audit.withdrawals:
        witness = row.counterexample
        a, b = witness["a"], witness["b"]
        assert witness["r"] and not witness["p"]
        assert [
            i for i, ok in enumerate([a or b, not a, not b, False, a or b]) if not ok
        ] == row.indices


def test_partial_search_retains_known_dependency_and_never_claims_exhaustion():
    names = [f"{c}{n}" for n in range(7) for c in "ab"]
    check = {
        "symbols": dict.fromkeys(["r", *names], "bool"),
        "domain": names,
        "premises": {"observed": "r"},
        "conclusion": "r and (" + " or ".join(f"(a{i} and b{i})" for i in range(7)) + ")",
    }
    audit = check_entailment(check, timeout_ms=10000).domain_audit
    assert not audit.complete and audit.status == "conditional" and audit.counterexample
    assert len(audit.withdrawals) == 64 and "64" in audit.reason


def test_timeout_after_the_proof_does_not_clear_the_background(monkeypatch):
    arg, rev = survey()
    times = iter([0.0] * 5)
    monkeypatch.setattr("holdsup.logic.monotonic", lambda: next(times, 10.0))
    engine = Analyzer(arg, rev, options={"require": ["domain"]})
    report = engine.evaluate()
    proof = report.steps["infer"].logic
    assert proof.status == "entailed"
    assert proof.domain_audit.status == "incomplete"
    assert "infer" in report.context.incomplete_checks
    assert engine.robust().coverage == "unknown"


def test_irrelevant_local_assumption_cannot_strengthen_a_handoff_in_strict_mode():
    arg = {
        "thesis": "end",
        "claims": {key: {"proposition": key} for key in ("start", "mid", "end")},
        "steps": {
            "a": {"premises": ["start"], "conclusion": "mid", "force": "necessary"},
            "b": {"premises": ["mid"], "conclusion": "end", "force": "necessary"},
        },
    }
    common = {"claim": "mid", "period": "today", "scenario": "base"}
    binding = {"x": {**common, "unit": "items"}, "ok": {**common, "atom": "valid"}}
    shared = {"symbols": {"x": "int", "ok": "bool"}, "bindings": binding}
    rev = {
        "evidence": [{"claim": "start", "stance": "supports", "source": "Fixture"}],
        "checks": {
            "a": {
                **shared,
                "premises": {"start": "x >= 40 and ok"},
                "domain": ["x >= 50"],
                "conclusion": "x >= 25 and ok",
            },
            "b": {
                **shared,
                "premises": {"mid": "x >= 50 and ok"},
                "conclusion": "x > 45 and ok",
            },
        },
    }
    assert analyze(arg, rev).verdict == "supported"
    report = analyze(arg, rev, options={"require": ["domain"]})
    assert report.steps["a"].logic.domain_audit.status == "independent"
    assert report.verdict == "unsupported"
    assert any("assumes more" in w for w in report.warnings)


def test_strict_review_surfaces_a_translation_repeating_the_conclusion():
    arg, rev = survey()
    check = rev["checks"]["infer"]
    check["premises"]["sample"] = check["conclusion"]
    test = analyze(arg, rev, options={"require": ["domain"]})
    assert test.steps["infer"].logic.repeated_inputs == ["sample"]
    assert test.steps["infer"].local == "open"
    assert "repeated_conclusion" in [i.code for i in test.steps["infer"].inference.issues]
    rev["assessments"] = {
        "infer": {
            "relevance": "pass",
            "warrant": "pass",
            "sufficiency": "pass",
            "reason": "Explicit approval of this translation in a test fixture.",
        }
    }
    assert analyze(arg, rev, options={"require": ["domain"]}).verdict == "supported"
