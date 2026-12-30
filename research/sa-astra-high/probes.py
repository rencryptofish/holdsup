"""Ask if a target can be derived in a case where a second claim is not accepted.

Both claims are evaluated under *the same* root assignment. A shared cause can
make claims move together even without a directed path between them.
"""

from __future__ import annotations

import argparse

from annotate import verify
from archive import responses
from cached import memoize_locations
from sources import HERE, NAMES, read, save
from stress import incoming, inputs_only, minimum, positive_ancestors, support_path

from holdsup import Analyzer
from holdsup.scenarios import ScenarioQuery, Space
from holdsup.symbolic import Budget, Symbolic

PAIRS = {
    "intro": [("thesis", "race"), ("thesis", "recognition")],
    "I": [("role", "expert"), ("role", "agent"), ("role", "scale")],
    "II": [
        ("warning", "compress"),
        ("warning", "speed"),
        ("speed", "compress"),
        ("compress", "fleet"),
        ("by2030", "compress"),
        ("by2030", "stages"),
    ],
    "IIIa": [("domestic", "feasible"), ("domestic", "race"), ("race", "energy")],
    "IIIb": [("action", "state"), ("action", "exposure")],
    "IIIc": [("danger", "solvable"), ("solvable", "oversight")],
    "IIId": [("prevail", "danger"), ("prevail", "race")],
    "IV": [
        ("state", "project"),
        ("project", "state"),
        ("state", "private"),
        ("state", "desirable"),
    ],
    "V": [("duty", "stakes"), ("duty", "uncertain")],
    "series": [
        ("by2030", "role"),
        ("by2030", "compress"),
        ("by2030", "speed"),
        ("by2030", "agent"),
        ("by2030", "fleet"),
        ("by2030", "stages"),
        ("role", "agent"),
        ("speed", "compress"),
        ("compress", "fleet"),
        ("project", "by2030"),
        ("secure", "role"),
        ("lead", "by2030"),
        ("thesis", "role"),
        ("thesis", "by2030"),
        ("thesis", "project"),
        ("thesis", "compress"),
        ("thesis", "danger"),
    ],
}


def solve_pair(g, e, target, condition, variable=False):
    if target == condition:
        return {"coverage": "same_node"}
    if target not in incoming(g):
        return {"coverage": "no_inference"}
    roots = sorted(set(inputs_only(g, target)) & e._eligible)
    steps = g.steps.keys() & e._eligible
    spec = ScenarioQuery(
        target=target,
        candidates=sorted(steps.union(roots)) if variable else roots,
        assume=[] if variable else sorted(steps),
        explain=False,
        timeout_ms=60000,
    )
    space = Space(e, spec)
    budget = Budget(60000)
    goal = space.compile(budget)
    status = Symbolic(e._graph, f"c:{condition}", space.disabled, space.switches, [], budget)
    # Translation identifies exactly the same named switches in the two Z3 contexts.
    if set(status.vars) != set(goal.vars):
        raise RuntimeError("Mismatched assumptions")
    possible = {}
    query = goal.predicates["in"]
    for label in ("in", "out", "undecided"):
        gate = status.predicates[label].translate(goal.ctx)
        goal.predicates["in"] = goal.all([query, gate])
        active = minimum(goal)
        if active is None:
            continue
        report = space.scenario(active).replay(e)
        if report.claims[condition].label != label or report.claims[target].label != "in":
            raise RuntimeError("Paired witness failed replay")
        possible[label] = {
            "grants": sorted(set(active) & set(roots)),
            "steps": sorted(set(active) & steps) if variable else "all",
            "condition_status": report.claims[condition].status,
            "target_status": report.claims[target].status,
            "support": support_path(g, report, target),
        }
    state = (
        "unreachable"
        if not possible
        else ("required" if set(possible) == {"in"} else "can_be_absent")
    )
    return {"coverage": state, "witnesses": possible}


def run(key):
    labels = verify(key)["topics"]
    out = {}
    for arm in "ABC":
        g = responses(key, arm, capture=False).argument
        if not g:
            continue
        e = Analyzer(g, timeout_ms=60000)
        ids = {k: v[arm] for k, v in labels.items()} | {"thesis": g.thesis}
        out[arm] = {}
        for goal, condition in PAIRS[key]:
            a, b = ids[goal], ids[condition]
            row = {"target": a, "condition": b}
            if a and b:
                row["support_ancestor"] = b in positive_ancestors(g, a)
                row["fixed"] = solve_pair(g, e, a, b)
                row["optional"] = solve_pair(g, e, a, b, True)
            out[arm][goal + "/" + condition] = row
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("keys", nargs="*")
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    for key in args.keys or (*NAMES, "series"):
        if key not in (*NAMES, "series"):
            raise ValueError(key)
        with memoize_locations():
            r = run(key)
        path = HERE / "probes" / f"{key}.json"
        if args.write:
            save(path, r)
        elif read(path) != r:
            raise ValueError("Recheck " + key)
        for arm, rows in r.items():
            print(
                key,
                arm,
                {
                    q: row["fixed"]["coverage"] if "fixed" in row else "unmatched"
                    for q, row in rows.items()
                },
                flush=True,
            )
