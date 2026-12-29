from copy import deepcopy

import pytest

from holdsup import Analyzer, analyze
from holdsup.comparison import compare_policies, compare_readings, compare_views
from holdsup.provenance import bind_review


def test_cutoff_excludes_later_statements_including_eligible_grants(case):
    a, r = case("trajectory")
    historical = Analyzer(a, r, as_of="2024-06-30")
    result = historical.evaluate()
    assert not set(result.claims) & {"tasks", "gap"}
    assert "proxy" not in result.steps and "evaluation_scope" not in result.objections
    assert {
        "claim:tasks",
        "claim:gap",
        "assessment:proxy",
        "step:proxy",
        "objection:evaluation_scope",
    } <= result.audit.excluded.keys()
    assert "tasks" not in result.sensitivity.candidates
    assert historical.robust(target="agi_2027").minimum_cost.on == [
        "autonomy",
        "sustain",
        "transfer",
    ]
    with pytest.raises(ValueError, match="unknown"):
        historical.evaluate(assume=["tasks"])
    # A family withdrawal is a different question. The task claim still exists.
    model = Analyzer(a, r, withdraw_families=["metr_2026"])
    assert "tasks" in model.evaluate().sensitivity.candidates
    assert len(model.robust(target="agi_2027").minimal) == 2
    kept = Analyzer(a, r, options={"withdraw_findings": ["metr_gap"]})
    assert kept.robust(target="agi_2027").minimum_cost.on == ["sustain", "transfer"]
    views = compare_views(a, r)
    assert "tasks" not in views.as_argued.claims and "tasks" in views.with_external.claims


def test_partial_dates_review_dates_and_event_dates(simple, approval):
    simple["claims"]["c"]["event_on"] = "2030-01-01"
    simple["steps"]["other"]["available_on"] = "2025-02-01"
    r = {
        "evidence": [{"claim": "c", "stance": "supports", "source": "a", "date": "2025-02"}],
        "assessments": {"other": approval},
    }
    assert analyze(simple, r, as_of="2025-02-12").verdict == "unsupported"
    assert analyze(simple, r, as_of="2025-02-28").verdict == "supported"
    assert (
        analyze(
            simple, bind_review(simple, r, reviewed_on="2026-02-22"), as_of="2025-02-28"
        ).verdict
        == "unsupported"
    )
    assert "other" not in analyze(simple, {"assumptions": ["other"]}, as_of="2024-01-01").steps
    with pytest.raises(ValueError):
        analyze(simple, r, as_of="2027-02-29")
    with pytest.raises(ValueError, match="unavailable"):
        analyze(simple, r, as_of="2024-01-01", options={"undated": "exclude"})


def test_priority_reasons_challenge_and_family_lineage(simple, approval):
    sources = [
        {
            "id": "primary",
            "family": "study",
            "claim": "c",
            "stance": "supports",
            "source": "source A",
        },
        {
            "id": "independent",
            "family": "replication",
            "claim": "c",
            "stance": "supports",
            "source": "source B",
        },
        *[
            {
                "id": f"copy{i}",
                "family": "summary",
                "claim": "c",
                "stance": "contradicts",
                "source": f"copy {i}",
            }
            for i in range(5)
        ],
    ]
    rev = {"evidence": sources, "assessments": {"other": approval}}
    policies = {
        "base": {},
        "priority": {
            "mode": "source_priority",
            "priorities": {
                "study": {"rank": 2, "reason": "Original figures cover the period."}
            },
        },
    }
    reports = compare_policies(simple, bind_review(simple, rev), policies)
    assert reports["base"].claims["c"].status == "conflicting"
    assert reports["priority"].verdict == "supported"
    assert len(reports["priority"].audit.findings) == 7
    assert "Original figures" in reports["priority"].audit.policy_decisions["c"]
    assert reports["priority"].audit.revisions.status == "current"
    policies["priority"]["priorities"]["summary"] = {"rank": 2, "reason": "Newer figures."}
    assert compare_policies(simple, rev, policies)["priority"].verdict == "unsupported"
    rev["challenges"] = {
        "q": {"finding": "primary", "ruling": "upheld", "reason": "Misquoted."}
    }
    result = analyze(simple, rev, withdraw_families=["summary"])
    assert result.verdict == "supported" and len(result.claims["c"].evidence) == 1
    assert (
        not result.audit.findings[0].used
        and result.audit.findings[0].challenges["q"].ruling == "upheld"
    )
    with pytest.raises(ValueError, match="unknown evidence"):
        analyze(simple, rev, options={"withdraw_findings": ["typo"]})


def test_objection_requires_its_particular_inference(simple, approval):
    simple["claims"]["x"] = {"proposition": "This is a relevant exception."}
    simple["steps"]["relevance"] = {"premises": ["a"], "conclusion": "x"}
    simple["objections"] = {
        "against": {"by": "x", "target": "other", "kind": "undercut", "via": "relevance"}
    }
    rev = {
        "assessments": {"other": approval},
        "evidence": [
            {"claim": k, "stance": "supports", "source": "fiction"} for k in ("a", "c", "x")
        ],
    }
    engine = Analyzer(simple, rev)
    assert engine.evaluate().verdict == "supported"
    assert engine.evaluate(assume=["relevance"]).verdict == "unsupported"
    assert engine.robust(candidates=["relevance"]).conditions[0].off == ["relevance"]
    simple["objections"]["against"]["via"] = "joint"
    with pytest.raises(ValueError, match="via"):
        analyze(simple, rev)


def test_three_separate_views_and_explicit_edit(library):
    a, r = library
    r["evidence"].append(
        {
            "id": "attendance",
            "claim": "total",
            "layer": "external",
            "stance": "supports",
            "source": "Hypothetical full attendance register",
        }
    )
    fixed = deepcopy(a)
    fixed["claims"]["steady"] = {
        "origin": "reconstructed",
        "proposition": "Visits on other days held steady.",
    }
    fixed["steps"]["scope"]["premises"].append("steady")
    rr = deepcopy(r)
    rr["checks"]["scope"]["premises"]["steady"] = "other_after == other_before"
    rr["assumptions"].append("steady")
    repair = {
        "description": "Add a premise",
        "scope_cost": "Assumes no displacement.",
        "argument": fixed,
        "review": rr,
    }
    views = compare_views(a, r, target="total", repair=repair)
    assert views.as_argued.verdict == "unsupported"
    assert views.with_external.verdict == "supported"
    assert views.with_external.steps["scope"].local == "rejected"
    assert views.with_repair.steps["scope"].local == "entailed"
    assert views.with_repair.claims["total"].supporting_steps == ["scope"]
    assert any(e.path == ["argument", "claims", "steady"] for e in views.edits)
    assert views.scope_cost == "Assumes no displacement."


def test_compare_readings_surfaces_a_stable_proof_after_a_stronger_reading(case):
    doc, rev = case("power")
    strong = deepcopy(doc)
    strong["claims"]["energy"]["proposition"] = "The load must consume 876 TWh."
    result = compare_readings(
        {
            "literal": {"description": "Original", "argument": doc, "review": rev},
            "strong": {"description": "Extreme", "argument": strong, "review": rev},
        },
        target="state_scale",
    )
    diff = result.smallest_flips[0]
    assert set(diff.unchanged_proofs) == {"convert", "compare_oregon", "compare_washington"}
    assert len(diff.argument_edits) == 1 and not diff.review_edits
    assert diff.changed_labels == ["energy", "state_scale"]


def test_dated_grants_and_family_dependent_review_items(simple, approval):
    review = {
        "assumptions": ["c"],
        "grant_details": {
            "c": {"available_on": "2026-04-01", "reason": "A later hypothetical assumption."}
        },
        "assessments": {"other": {**approval, "depends_on": ["study"]}},
    }
    bound = bind_review(simple, review)
    current = analyze(simple, bound)
    assert current.verdict == "conditional"
    old = analyze(simple, bound, as_of="2025-01-01")
    assert "grant:c" in old.audit.excluded and old.assumptions == []
    withdrawn = analyze(simple, bound, withdraw_families=["study"])
    assert withdrawn.steps["other"].local == "open"
    assert withdrawn.verdict == "unsupported"
    bound.grant_details["c"].reason = "Different rationale."
    assert analyze(simple, bound).audit.revisions.stale == {"grant:c": ["record"]}
