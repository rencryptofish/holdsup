"""Targeted sensitivity tests on the first full-series reading, chosen after inspecting it."""

from __future__ import annotations

import argparse
from itertools import product

from archive import responses
from cached import memoize_locations
from probes import solve_pair
from sources import HERE, PRIVATE, read, save
from stress import inputs_only

from holdsup import Analyzer

TARGETS = [
    "agents",
    "agi",
    "copies",
    "decade",
    "fast",
    "gradual",
    "super",
    "secure",
    "lead",
    "project",
    "projectNeed",
    "defense",
    "realism",
]

# These are hypothetical settings. Adding an objection supposes the obstacle
# is binding, beyond simply acknowledging the author's discussion of a risk.
CASES = [
    ("base", "One shortest route", [], []),
    ("delay", "The final tasks delay automation", ["lag"], []),
    ("recover", "Later models finish the job", ["lag", "finish"], []),
    (
        "no_upgrade",
        "Keep catch-up possible without endorsing the forecast",
        ["lag", "finish"],
        ["gradualRoute"],
    ),
    ("no_agents", "Models remain expert chatbots", ["lag", "finish", "chatOnly"], []),
    ("wait", "Experiments must wait for compute", ["wait"], []),
    (
        "economize",
        "Smaller, better chosen experiments ease the constraint",
        ["wait", "selectivity", "smallTests"],
        [],
    ),
    ("harder", "More research only maintains progress", ["harder"], []),
    ("capacity", "Extra research outpaces diminishing returns", ["harder", "staff"], []),
    (
        "no_compression",
        "Withdraw the inference from copies to research speed",
        [],
        ["multiplyEffort"],
    ),
    ("no_project", "Withdraw the forecast of a government project", [], ["stateResponse"]),
    ("no_2027", "Withdraw the inference to a 2027 researcher", [], ["researcher"]),
    (
        "bypass_2027",
        "Allow the staged route without the 2027 inference",
        ["lag", "finish"],
        ["researcher"],
    ),
    ("data_wall", "Data availability binds", ["scarcity", "repetition"], []),
    (
        "stalled_reply",
        "Add practice while the research premise is withheld",
        ["scarcity", "repetition", "practice"],
        [],
    ),
    ("all", "Every eligible starting claim, including objections", [], []),
    (
        "both_relieved",
        "Remove the chatbot limit and one basis for a data ceiling",
        [],
        ["chatOnly", "scarcity"],
    ),
]
PAIRS = [
    ("super", "agi"),
    ("super", "decade"),
    ("super", "fast"),
    ("super", "agents"),
    ("super", "lag"),
    ("project", "super"),
    ("secure", "agi"),
    ("lead", "super"),
    ("projectNeed", "project"),
    ("realism", "super"),
    ("realism", "project"),
    ("realism", "agi"),
    ("realism", "decade"),
]


def calculate(quick=False):
    row = read(
        PRIVATE / "interim" / "series-A.json" if quick else HERE / "results" / "series.json"
    )["readings"]["A"]
    result = responses("series", "A", capture=False)
    g = result.argument
    engine = Analyzer(g, timeout_ms=60000)
    roots = set(inputs_only(g)) & engine._eligible
    initial = set(row["stress"]["minimum"])
    steps = g.steps.keys() & engine._eligible
    assert initial <= roots
    output = {"cases": [], "pairs": {}}
    for key, title, add, remove in CASES:
        start = roots if key in ("all", "both_relieved") else initial
        if not set(add) <= roots or not set(remove) <= steps | roots:
            raise ValueError(key)
        assume = (start | set(add) | steps) - set(remove)
        report = engine.evaluate(assume=assume, explore=False)
        output["cases"].append(
            {
                "key": key,
                "name": title,
                "grants": sorted(assume - steps),
                "withdrawn_steps": sorted(steps - assume),
                "targets": {k: report.claims[k].status for k in TARGETS},
                "active": [k for k, o in report.objections.items() if o.status == "active"],
                "via": {k: report.claims[k].supporting_steps for k in TARGETS},
            }
        )
    # Work back from the all-roots case. Withhold an input only, never remove
    # a whole claim by fiat. Verify the least-cost result on the grounded graph.
    full = engine.robust(
        assume=sorted(roots | steps),
        withdraw_candidates=sorted(roots),
        candidates=[],
        explain=False,
        timeout_ms=60000,
    )
    if not full.complete:
        raise RuntimeError(full.partial)
    from stress import minimum

    from holdsup.scenarios import Space
    from holdsup.symbolic import Budget

    space = Space(engine, full.query)
    sym = space.compile(Budget(60000))
    best = minimum(sym)
    if best is None:
        raise RuntimeError("Cannot restore from the roots")
    best_case = space.scenario(best).replay(engine)
    assert best_case.verdict == "conditional"
    output["minimum_removals_from_all"] = best
    output["necessary_removals_from_all"] = sym.mandatory("in", best).model_dump()["on"]
    # Counterfactual about an underwriting step alone. Quantify over all
    # assignments, including those not represented by the controls below.
    for goal, condition in PAIRS:
        output["pairs"][goal + "/" + condition] = {
            strategy: solve_pair(g, engine, goal, condition, variable)
            for strategy, variable in [("fixed", False), ("optional", True)]
        }
    # Check a compact Boolean description against all assignments in a
    # restricted challenge panel by replaying the actual graph.
    keys = [
        "chatOnly",
        "lag",
        "finish",
        "wait",
        "selectivity",
        "smallTests",
        "harder",
        "staff",
        "scarcity",
        "repetition",
    ]
    assert set(keys) <= roots - initial
    counts = dict.fromkeys(TARGETS, 0)
    restored = 0
    for values in product((False, True), repeat=len(keys)):
        chat, lag, finish, wait, select, small, harder, staff, scarce, repeat = values
        enabled = {k for k, v in zip(keys, values, strict=True) if v}
        report = engine.evaluate(assume=steps | initial | enabled, explore=False)
        successful = {k for k in TARGETS if report.claims[k].label == "in"}
        for k in successful:
            counts[k] += 1
        forecasts = (
            not chat
            and not (scarce and repeat)
            and (not wait or (select and small))
            and (not harder or staff)
            and (not lag or finish)
        )
        if forecasts != ("super" in successful):
            raise AssertionError(enabled)
        if ("super" in successful) != ("realism" in successful):
            raise AssertionError(enabled)
        restored += int("super" in successful and "agi" not in successful)
    output["challenge_panel"] = {
        "toggles": keys,
        "base": sorted(initial),
        "cases": 2 ** len(keys),
        "accepted": counts,
        "super_without_agi": restored,
    }
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    cli.add_argument("--quick", action="store_true")
    args = cli.parse_args()
    with memoize_locations():
        result = calculate(args.quick)
    path = (PRIVATE if args.quick else HERE) / "sensitivity.json"
    if args.write:
        save(path, result)
    elif read(path) != result:
        raise RuntimeError("Sensitivity result changed")
    print(result["challenge_panel"])
    print("Withhold", result["minimum_removals_from_all"])
    for row in result["cases"]:
        print(row["key"], [k for k, v in row["targets"].items() if v == "conditional"])
    print({k: v["fixed"]["coverage"] for k, v in result["pairs"].items()})
