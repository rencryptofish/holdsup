import json
import random
from itertools import product
from pathlib import Path

import pytest

from holdsup import Analyzer, Framework
from holdsup.scenarios import ScenarioResult
from holdsup.symbolic import Budget, Clause, Symbolic


def test_all_essay_outputs_against_256_reference_scenarios(case):
    engine = Analyzer(*case("trajectory"))
    root = Path(__file__).resolve().parents[1] / "examples" / "situational-awareness"
    data = json.loads((root / "results.json").read_text())["trajectory"]["scenarios"]
    switches = {k: engine._gates[k] for k in data["inputs"]}
    for i, target in enumerate(data["outputs"]):
        result = engine.robust(target=target, candidates=list(switches))
        assert result.complete and result.coverage == "some"
        assert result == ScenarioResult.from_json(result.model_dump_json())
        symbolic = Symbolic(
            engine._graph, "c:" + target, engine._disabled, switches, [], Budget(10000)
        )
        for mask, outcome in enumerate(data["accepted_masks"]):
            active = {k for bit, k in enumerate(switches) if mask & (1 << bit)}
            label = "in" if outcome & (1 << i) else "out"
            assert symbolic.evaluate(active) == label
            assert any(cond.matches(active) for cond in result.conditions) == (label == "in")
        for scenario in [
            *result.minimal,
            *result.witnesses.values(),
            result.minimum_cost,
            result.closest_pair.meets_goal,
            result.closest_pair.misses_goal,
        ]:
            assert scenario.replay(engine).claims[target].label == scenario.label
    role = engine.robust(target="agi_2027")
    assert role.conditions[0].model_dump() == {
        "on": ["autonomy", "sustain", "transfer"],
        "off": ["data_wall"],
    }
    decade = engine.robust()
    assert len(decade.conditions[0].on) == 6
    assert decade.conditions[0].off == ["data_wall", "serial_limit"]
    shortcut = engine.robust(candidates=["fast", "leap"])
    assert shortcut.minimum_cost.on == ["fast", "leap"]
    assert shortcut.candidate_kinds == {"fast": "intermediate", "leap": "inference"}


def test_long_conjunction_is_symbolic():
    keys = [f"p{i}" for i in range(80)]
    a = {
        "thesis": "t",
        "claims": {k: {"proposition": k} for k in [*keys, "t"]},
        "steps": {"joint": {"premises": keys, "conclusion": "t"}},
    }
    engine = Analyzer(a, {"assumptions": ["joint"]})
    assert engine.evaluate().sensitivity.minimal_assumptions == [sorted(keys)]
    r = engine.robust(timeout_ms=10000)
    assert r.conditions[0].on == sorted(keys) and r.conditions[0].off == []
    assert r.solver_checks < 3 * len(keys) and r.complete


def test_random_cyclic_components_and_signed_primes():
    rng = random.Random(9739)
    for case_no in range(150):
        nodes = [str(i) for i in range(rng.randint(2, 9))]
        graph = Framework(nodes, [(i, j) for i in nodes for j in nodes if rng.random() < 0.3])
        off = {k for k in nodes if rng.random() < 0.4}
        switches = nodes[:4]
        constraints = [Clause(on=["0"], off=["1"])] if case_no % 3 == 1 else []
        sym = Symbolic(
            graph, nodes[0], off, {k: k for k in switches}, constraints, Budget(5000)
        )
        worlds = {}
        for mask in product([False, True], repeat=len(switches)):
            active = frozenset(k for k, x in zip(switches, mask, strict=True) if x)
            actual = graph.grounded(off ^ active)[nodes[0]]
            assert sym.evaluate(set(active)) == actual
            if all(c.matches(set(active)) for c in constraints):
                worlds[active] = actual
        wins = [a for a, w in worlds.items() if w == "in"]
        assert {frozenset(a) for a in sym.minimal()} == {
            a for a in wins if not any(b < a for b in wins)
        }
        sufficient = []
        for mask in product([False, True, None], repeat=len(switches)):
            fixed = frozenset(
                (k, x) for k, x in zip(switches, mask, strict=True) if x is not None
            )
            hits = {
                label for on, label in worlds.items() if all((k in on) == v for k, v in fixed)
            }
            if hits == {"in"}:
                sufficient.append(fixed)
        primes = {x for x in sufficient if not any(y < x for y in sufficient)}
        assert {
            frozenset([(k, True) for k in c.on] + [(k, False) for k in c.off])
            for c in sym.sufficient("in")
        } == primes


def test_constrained_admissibility_and_costs(simple, approval):
    engine = Analyzer(simple, {"assessments": {"joint": approval, "other": approval}})
    r = engine.robust(costs={"c": 7})
    assert r.minimum_cost.on == ["a", "b"] and r.minimum_cost.cost == 2
    assert {tuple(s.on) for s in r.minimal} == {("c",), ("a", "b")}
    assert r.closest_pair.cost == 1
    assert r.closest_pair.meets_goal.label == "in"
    assert r.closest_pair.misses_goal.label == "out"
    force = [{"on": ["c"]}]
    r = engine.robust(clauses=force)
    assert r.coverage == "every" and r.conditions[0].on == r.conditions[0].off == []
    r = engine.robust(clauses=[*force, {"off": ["c"]}])
    assert r.coverage == "inconsistent" and not r.witnesses
    assert engine.robust(candidates=[]).coverage == "no"
    assert engine.robust(explain=False).conditions is None
    limited = engine.robust(limit=1)
    assert not limited.complete and set(limited.partial) == {"minimal", "conditions"}
    for kwargs in [
        dict(clauses=[{"on": ["x"]}]),
        dict(costs={"c": 0}),
        dict(candidates=["t"]),
        dict(target="c", assume=["c"]),
        dict(target="x"),
        dict(withdraw_candidates=["a"]),
    ]:
        with pytest.raises(ValueError):
            engine.robust(**kwargs)


def test_undecided_remains_a_distinct_outcome(simple, approval):
    simple["objections"] = {
        "a_c": {"by": "a", "kind": "rebut", "target": "c"},
        "c_a": {"by": "c", "kind": "rebut", "target": "a"},
    }
    engine = Analyzer(simple, {"assessments": {"other": approval}})
    r = engine.robust(candidates=["a", "c"])
    assert set(r.witnesses) == {"in", "out", "undecided"}
    assert r.witnesses["undecided"].on == ["a", "c"]
    assert r.cyclic_nodes > 0 and r.conditions[0].off == ["a"]
    assert engine.robust(candidates=["a", "c"], goal="undecided").minimum_cost.on == ["a", "c"]


def test_joint_withdrawals_and_replay(case):
    engine = Analyzer(*case("institutions"))
    r = engine.withdrawals(target="engagement")
    assert len(r.minimal) == 4 and all(len(s.on) == 2 for s in r.minimal)
    assert all(s.replay(engine).claims["engagement"].label == "out" for s in r.minimal)
    with pytest.raises(ValueError, match="accepted"):
        engine.withdrawals()
    e = Analyzer(*case("trajectory"))
    grant = e.robust().minimum_cost.on
    assert e.withdrawals(assume=grant, candidates=["leap"]).minimum_cost.withdraw == ["leap"]


def test_exhausted_query_never_claims_impossibility(simple, monkeypatch):
    engine = Analyzer(simple)
    times = iter([0.0, 1.0, 1.0])
    monkeypatch.setattr("holdsup.symbolic.monotonic", lambda: next(times))
    r = engine.robust(timeout_ms=1)
    assert r.coverage == "unknown" and not r.complete and r.minimal is None


def test_mandatory_conditions_differ_from_sufficient_conditions(simple, approval):
    # An imposed a is mandatory for all allowed completions. It adds nothing
    # to a sufficient condition relative to that restricted space.
    e = Analyzer(simple, {"assessments": {"joint": approval, "other": approval}})
    r = e.robust(clauses=[{"on": ["a"]}])
    assert r.mandatory.on == ["a"] and r.mandatory.off == []
    assert [x.on for x in r.conditions] == [["b"], ["c"]]
    assert e.robust(candidates=[]).mandatory is None
    assert e.robust().mandatory.on == []
