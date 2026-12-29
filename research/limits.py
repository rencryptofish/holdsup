"""Exploratory probes for HoldsUp 0.1. No writes, external requests or new dependencies.

Run from the repository root with uv run python research/limits.py.
"""

import json
from fractions import Fraction
from itertools import product
from pathlib import Path

import z3

from holdsup import Analyzer, analyze, check_entailment

ROOT = Path(__file__).resolve().parents[1] / "examples" / "situational-awareness"


def case(name):
    return tuple(
        json.loads((ROOT / f"{name}{suffix}.json").read_text(encoding="utf-8"))
        for suffix in ("", ".review")
    )


def changed_meaning():
    arg, review = case("power")
    old = arg["claims"]["energy"]["proposition"]
    arg["claims"]["energy"]["proposition"] = old.replace("87.6", "876")
    assert arg["claims"]["energy"]["proposition"] != old
    report = analyze(arg, review)
    print("Edited prose, old review:", report.claims["energy"].status, report.warnings)

    # A downstream reviewer independently translates the SAME intermediate quantity.
    arg, review = case("power")
    review["checks"]["compare_washington"]["premises"]["energy"] = "cluster == 876"
    report = analyze(arg, review)
    names = ["convert", "compare_washington"]
    print("Mismatched local translations:", [report.steps[s].logic.status for s in names])
    # Deliberately bind the names only for this quantity, jurisdiction and period.
    combined = check_entailment(
        {
            "symbols": {"annual_twh": "real"},
            "premises": {
                "upstream": review["checks"]["convert"]["conclusion"].replace(
                    "consumption", "annual_twh"
                ),
                "downstream": review["checks"]["compare_washington"]["premises"][
                    "energy"
                ].replace("cluster", "annual_twh"),
            },
            "conclusion": "annual_twh > 0",
        }
    )
    print("Same quantity after binding:", combined.status, combined.core)


def both_sides(review):
    spec = review["checks"]["add_bands"]
    for bound in [3, 5, 7]:
        yes, no = [
            check_entailment({**spec, "conclusion": f"hardware + efficiency {op} {bound}"})
            for op in (">=", "<")
        ]
        # The prototype only exercises the three consistent, non-vacuous cases.
        status = {
            ("entailed", "counterexample"): "required",
            ("counterexample", "counterexample"): "possible either way",
            ("counterexample", "entailed"): "ruled out",
        }.get((yes.status, no.status), "inspect both solver statuses")
        print(f"Gain >= {bound}:", yes.status, "/", no.status, "=>", status)
        if yes.counterexample and no.counterexample:
            print("  Witnesses for and against:", no.counterexample, yes.counterexample)


def rounding():
    """Change the decision boundary and the precision independently."""
    _, review = case("power")
    base = review["checks"]["compare_washington"]
    readings = json.loads((ROOT / "results.json").read_text())["sources"]["state_profiles"]
    wa = readings["washington"]
    for threshold in (90, 95):
        for value in (wa["essay_twh"], wa["profile_twh"]):
            spec = {
                **base,
                "premises": {**base["premises"], "washington": f"state == {value}"},
                "conclusion": f"100 * cluster >= {threshold} * state",
            }
            print(f"Washington {threshold}%, {value} TWh:", check_entailment(spec).status)


def complete_rules(inputs, wins):
    """Find minimal partial assignments guaranteeing acceptance across all free switches.

    Enumerate ternary patterns only because there are eight switches in this case.
    A 0 means a grant is absent. It does not assert that a proposition is false.
    """
    n = len(inputs)
    all_masks = set(range(1 << n))
    by_bit = [{m for m in all_masks if m & (1 << i)} for i in range(n)]
    solutions = []
    for states in product((None, False, True), repeat=n):
        fixed = frozenset((i, v) for i, v in enumerate(states) if v is not None)
        if any(c <= fixed for c in solutions):
            continue
        matching = all_masks
        for i, value in fixed:
            matching = matching & by_bit[i] if value else matching - by_bit[i]
        if matching and matching <= wins:
            solutions.append(fixed)
    return [
        " & ".join(("+" if state else "-") + inputs[i] for i, state in sorted(solution))
        for solution in solutions
    ]


def toy_probability(wins):
    """Six grant switches, each on in 80% of hypothetical reviews. No objections active.

    Optimize over all joint distributions with these marginals. This is a
    sensitivity demonstration, not a forecast or a probability elicitation.
    """
    masses = [z3.Real(f"m{m}") for m in range(64)]
    p = z3.RealVal("4/5")
    constraints = [m >= 0 for m in masses] + [z3.Sum(masses) == 1]
    for bit in range(6):
        constraints.append(z3.Sum([m for i, m in enumerate(masses) if i & (1 << bit)]) == p)
    selected = [m for i, m in enumerate(masses) if i in wins]
    objective = z3.Sum(selected)
    bounds = []
    for direction in ("minimize", "maximize"):
        solver = z3.Optimize()
        solver.add(*constraints)
        handle = getattr(solver, direction)(objective)
        if solver.check() != z3.sat:
            raise RuntimeError("No optimum for the supplied probability constraints")
        bounds.append(Fraction(str(handle.value())))  # Z3 can return an integer for zero.
    independent = sum(
        Fraction(4, 5) ** i.bit_count() * Fraction(1, 5) ** (6 - i.bit_count())
        for i in range(64)
        if i in wins
    )
    assert bounds[0] <= independent <= bounds[1]
    return [f"{100 * float(x):.6g}%" for x in (*bounds, independent)]


def forecast():
    arg, review = case("trajectory")
    both_sides(review)
    engine = Analyzer(arg, review)
    table = json.loads((ROOT / "results.json").read_text())["trajectory"]["scenarios"]
    switches = table["inputs"]
    assert switches[-2:] == ["data_wall", "serial_limit"] and len(switches) == 8
    accepted = {"agi_2027": set(), "super_2030": set()}
    for mask in range(1 << len(switches)):
        grants = [k for i, k in enumerate(switches) if mask & (1 << i)]
        report = engine.evaluate(assume=grants, explore=False)
        for name, wins in accepted.items():
            if report.claims[name].label == "in":
                wins.add(mask)
    for name, wins in accepted.items():
        print(name, complete_rules(switches, wins))
        print("  Toy low, high, independent:", *toy_probability(wins))

    print("Default vs allowing a shortcut to the intermediate forecast:")
    for candidates in (None, ["fast", "leap"]):
        print(" ", engine.evaluate(candidates=candidates).sensitivity.minimal_assumptions)
    role = {**arg, "thesis": "agi_2027"}
    for remove in [set(), {"gap"}, {"tasks", "gap"}]:
        review_copy = {
            **review,
            "evidence": [e for e in review["evidence"] if e["claim"] not in remove],
        }
        result = analyze(role, review_copy)
        print("Withhold", sorted(remove), "=>", result.sensitivity.minimal_assumptions)


def search_limit():
    inputs = [f"p{i}" for i in range(11)]
    argument = {
        "thesis": "t",
        "claims": {k: {"proposition": k} for k in [*inputs, "t"]},
        "steps": {"joint": {"premises": inputs, "conclusion": "t"}},
    }
    engine = Analyzer(argument, {"assumptions": ["joint"]})
    print("11 unknowns in a simple conjunction:", engine.evaluate().sensitivity.skipped)
    assert engine.evaluate(assume=inputs).verdict == "conditional"


if __name__ == "__main__":
    changed_meaning()
    rounding()
    forecast()
    search_limit()
