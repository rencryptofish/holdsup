import runpy
from itertools import product
from pathlib import Path

import pytest

from holdsup import Analyzer
from holdsup.planning import Plan, PlanQuery, plan_checks
from holdsup.symbolic import BudgetExceeded

RESEARCH = Path(__file__).resolve().parents[1] / "research" / "sa-2026-12-28"


def impact(plan, name):
    return next(i for i in plan.checks if i.id == name)


def binary_check(key):
    return {
        "kind": "measurement",
        "question": f"Can we establish {key}?",
        "favorable": {"assume": [key]},
        "unfavorable": {"withdraw": [key]},
    }


def test_two_forecast_paths_and_upstream_route_loss():
    data = runpy.run_path(str(RESEARCH / "replay.py"))
    graph, review = data["checked_inputs"](data["read"](RESEARCH / "extension.json"))
    engine = Analyzer(
        graph, review, options={"require_bound": True}, as_of=data["CUTOFF"], timeout_ms=10000
    )
    plan = plan_checks(engine)
    assert plan.complete, plan.partial
    assert len(plan.checks) == 32 and not any(i.changes_target for i in plan.checks)
    assert plan.required_on == sorted(data["CORE"])
    assert plan.required_off == sorted(data["BLOCKERS"])
    assert {i.id for i in plan.checks[:6]} == set(data["CORE"] + data["BLOCKERS"])
    assert len(plan.possibilities.conditions) == 2
    for key in data["CORE"] + data["BLOCKERS"]:
        check = impact(plan, key)
        assert check.can_change_target
        assert check.required_answer == ("favorable" if key in data["CORE"] else "unfavorable")
        losing = check.outcomes["unfavorable" if key in data["CORE"] else "favorable"]
        assert losing.coverage == "no" and len(losing.unnecessary) == 11
        assert [r.status for r in losing.routes] == ["lost", "lost"]
        for witness in check.decision_witness.values():
            witness.replay(engine)

    cut = impact(plan, "transfer").outcomes["unfavorable"]
    assert [r.status for r in cut.routes] == ["lost", "survives"]
    assert cut.required.on == sorted(data["CORE"] + data["LATER"])
    assert cut.required.off == sorted(data["BLOCKERS"])
    assert cut.unnecessary == ["autonomy"]
    assert cut.witnesses["in"].replay(engine).claims["ready"].supporting_steps == ["finish"]

    both = plan_checks(engine, assume=data["CORE"] + data["DIRECT"] + data["LATER"], limit=1)
    cut = impact(both, "substitution")
    assert cut.distinguishes_routes and "ready" in cut.changed_supports
    assert not cut.changes_target and cut.can_change_target is False
    before, after = cut.outcomes["unresolved"], cut.outcomes["unfavorable"]
    assert before.label == after.label == "in"
    assert before.supporting_steps == after.supporting_steps == ["leap"]
    assert before.support_trace["ready"] == ["ahead", "finish"]
    assert after.support_trace["ready"] == ["finish"]
    assert after.replay(engine).claims["ready"].supporting_steps == ["finish"]


def test_joint_unknowns_replay_and_priorities(simple, approval):
    engine = Analyzer(simple, {"assessments": {"joint": approval}})
    plan = plan_checks(
        engine, candidates=["a", "b"], costs={"a": 5, "b": 2, "joint": 1}, budget=4
    )
    assert plan.complete and plan.required_on == ["a", "b"]
    assert [i.id for i in plan.checks] == ["b", "joint", "a"]
    probe = impact(plan, "a")
    assert not probe.within_budget and probe.check.cost == 5
    assert not probe.changes_target and probe.can_change_target
    assert probe.required_answer == "favorable"
    yes, no = probe.outcomes["favorable"], probe.outcomes["unfavorable"]
    assert yes.label == "out" and yes.coverage == "some"
    assert yes.required.on == ["b"] and yes.routes[0].remaining.on == ["b"]
    assert no.coverage == "no" and no.unnecessary == ["b"]
    assert yes.witnesses["in"].cost == 7
    assert probe.decision_witness["favorable"].on == ["a", "b"]
    assert probe.decision_witness["unfavorable"].on == ["b"]
    assert Plan.from_json(plan.model_dump_json()) == plan
    with pytest.raises(ValueError, match="inputs"):
        yes.replay(Analyzer(simple))
    plan = plan_checks(engine, candidates=["a", "b"], costs={"b": 1}, feasible={"b": False})
    assert plan.checks[0].id == "a" and plan.checks[-1].id == "b"


def test_overlapping_conditions_and_connected_constraints(simple, approval):
    engine = Analyzer(simple, {"assessments": {"joint": approval, "other": approval}})
    plan = plan_checks(engine)
    cut = impact(plan, "joint").outcomes["unfavorable"]
    assert cut.required.on == ["c"] and cut.unnecessary == ["a", "b"]
    assert {r.status for r in cut.routes} == {"weakened", "survives"}
    partial = plan_checks(engine, limit=1)
    assert not partial.complete and "possibilities: conditions" in partial.partial
    assert impact(partial, "joint").outcomes["unfavorable"].required.on == ["c"]

    # Link a and b. No two legal assignments can differ on just a.
    linked = plan_checks(
        engine,
        candidates=["a", "b"],
        clauses=[{"on": ["a"], "off": ["b"]}, {"off": ["a"], "on": ["b"]}],
    )
    probe = impact(linked, "a")
    assert probe.required_answer == "favorable"
    assert probe.can_change_target is False and not probe.outcomes["favorable"].admissible
    assert probe.outcomes["favorable"].coverage == "every"
    assert probe.outcomes["unresolved"].unnecessary is None
    forced = plan_checks(engine, candidates=["a", "b"], clauses=[{"on": ["a"]}])
    assert not forced.baseline_admissible
    probe = impact(forced, "a")
    assert probe.outcomes["unfavorable"].coverage == "inconsistent"
    assert probe.required_answer is None and probe.can_change_target is False

    # A quick win would be misleading when the only winning answer is prohibited.
    prohibited = plan_checks(engine, clauses=[{"off": ["c"]}])
    assert prohibited.baseline_admissible
    assert impact(prohibited, "c").changes_target
    assert [i.id for i in prohibited.checks[:2]] == ["a", "b"]


def test_nonmonotone_coverage_and_indispensable_switches_match_enumeration(simple, approval):
    simple["objections"] = {"attack": {"by": "c", "kind": "undercut", "target": "joint"}}
    engine = Analyzer(simple, {"assessments": {"joint": approval}})
    plan = plan_checks(engine)
    assert plan.complete
    for check in plan.checks:
        for branch in check.outcomes.values():
            free = sorted(
                set(plan.possibilities.candidates) - set(branch.assume + branch.withdraw)
            )
            winning = []
            for bits in product([True, False], repeat=len(free)):
                on = {k for k, bit in zip(free, bits, strict=True) if bit}
                after = engine.evaluate(
                    assume=on.union(branch.assume), withdraw=branch.withdraw, explore=False
                )
                if after.claims["t"].label == "in":
                    winning.append(on)
            if not winning:
                assert branch.coverage == "no" and branch.required is None
                continue
            assert branch.coverage == ("every" if len(winning) == 2 ** len(free) else "some")
            assert branch.required.on == sorted(set.intersection(*winning))
            assert branch.required.off == sorted(set(free) - set.union(*winning))
            assert branch.unnecessary == [
                k for k in free if all((row ^ {k}) in winning for row in winning)
            ]
            for witness in branch.witnesses.values():
                witness.replay(engine)


def test_defenses_are_part_of_the_support_trace(simple):
    simple["objections"] = {
        "attack": {"by": "a", "kind": "rebut", "target": "t"},
        "one": {"by": "b", "kind": "rebut", "target": "a"},
        "two": {"by": "c", "kind": "rebut", "target": "a"},
    }
    review = {
        "evidence": [{"claim": k, "stance": "supports", "source": k} for k in simple["claims"]]
    }
    plan = plan_checks(Analyzer(simple, review), candidates=[])
    probe = impact(plan, "b")
    assert not probe.changes_target and probe.distinguishes_routes
    assert probe.outcomes["unresolved"].direct_support == ["b", "c", "t"]
    assert probe.outcomes["unfavorable"].direct_support == ["c", "t"]


def test_withdrawal_and_custom_grants_outside_the_candidate_set(simple, approval):
    engine = Analyzer(simple, {"assessments": {"joint": approval, "other": approval}})
    plan = plan_checks(
        engine, candidates=["a"], withdraw=["other"], checks={"survey": binary_check("b")}
    )
    assert plan.possibilities.coverage == "no"
    probe = impact(plan, "survey")
    assert probe.can_change_target and probe.required_answer == "favorable"
    assert probe.outcomes["favorable"].required.on == ["a"]
    assert probe.outcomes["favorable"].witnesses["in"].replay(engine).withdrawn == ["other"]
    with pytest.raises(ValueError, match="fixed withdrawal"):
        plan_checks(engine, withdraw=["b"], checks={"survey": binary_check("b")})


def test_unknown_coverage_and_limits_never_become_failed_checks(monkeypatch, simple):
    def stop(*args):
        raise BudgetExceeded

    monkeypatch.setattr("holdsup.planning._Completions.assess", stop)
    plan = plan_checks(Analyzer(simple))
    assert not plan.complete and "solver budget exhausted during check coverage" in plan.partial
    assert plan.checks and all(i.can_change_target is None for i in plan.checks)
    assert all(
        b.coverage == "unknown" and b.unnecessary is None
        for i in plan.checks
        for b in i.outcomes.values()
    )


@pytest.mark.parametrize("requirement", ["warrants", "causal"])
def test_held_step_needs_review_before_a_grant(simple, approval, requirement):
    simple["steps"]["joint"]["scheme"] = "CAUSAL"
    engine = Analyzer(
        simple, {"assessments": {"joint": approval}}, options={"require": [requirement]}
    )
    plan = plan_checks(engine)
    assert "joint" not in plan.possibilities.candidates
    assert all(i.id != "joint" for i in plan.checks)
    assert any(q.target == "joint" and q.withheld for q in plan.review_questions)
    for kwargs in [
        {"assume": ["joint"]},
        {"candidates": ["joint"]},
        {"checks": {"x": binary_check("joint")}},
    ]:
        with pytest.raises(ValueError, match="cannot grant"):
            plan_checks(engine, **kwargs)


def test_strict_sources_objections_and_unavailable_claims(simple):
    simple["objections"] = {"block": {"by": "a", "target": "t", "kind": "rebut"}}
    engine = Analyzer(simple, options={"strict": True})
    plan = plan_checks(engine)
    assert not plan.checks and not plan.possibilities.candidates
    assert any(q.target == "a" and q.withheld for q in plan.review_questions)
    assert any(q.target == "block" and q.withheld for q in plan.review_questions)
    with pytest.raises(ValueError, match="cannot grant"):
        plan_checks(engine, checks={"x": binary_check("a")})
    simple["claims"]["a"]["available_on"] = "2025-01-05"
    with pytest.raises(ValueError, match="unknown assumption"):
        plan_checks(Analyzer(simple, as_of="2025-01-03"), checks={"x": binary_check("a")})


@pytest.mark.parametrize(
    "bad",
    [
        {"costs": {"missing": 1}},
        {"feasible": {"missing": False}},
        {"budget": "-1/2"},
        {"assume": ["a"], "withdraw": ["a"]},
        {"timeout_ms": 0},
        {
            "checks": {
                "x": {**binary_check("a"), "favorable": {"assume": ["a"], "withdraw": ["a"]}}
            }
        },
    ],
)
def test_invalid_plan(simple, bad):
    with pytest.raises(ValueError):
        plan_checks(Analyzer(simple), bad)
    with pytest.raises(ValueError):
        plan_checks(Analyzer(simple), PlanQuery(), target="t")
