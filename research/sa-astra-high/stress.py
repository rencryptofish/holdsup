"""Exact conditional probes using the installed HoldsUp solver and grounded replay."""

from __future__ import annotations

from collections import defaultdict

import z3

from holdsup import Analyzer
from holdsup.scenarios import ScenarioQuery, Space
from holdsup.symbolic import Budget


def incoming(graph):
    routes = defaultdict(list)
    for sid, s in graph.steps.items():
        routes[s.conclusion].append(sid)
    return routes


def inputs_only(graph, target=None):
    # Omit the target even when the author just asserts it. Never grant the
    # article thesis directly for a subsidiary query either.
    return sorted(graph.claims.keys() - incoming(graph).keys() - {graph.thesis, target})


def positive_ancestors(graph, target):
    into = incoming(graph)
    seen = set()
    stack = [target]
    while stack:
        key = stack.pop()
        if key in seen:
            continue
        seen.add(key)
        for step in into[key]:
            stack.extend(graph.steps[step].inputs)
    return seen


def support_path(graph, report, target):
    # Include every active derivation, stopping at directly granted claims.
    claims = set()
    steps = set()
    stack = [target]
    while stack:
        key = stack.pop()
        if key in claims:
            continue
        claims.add(key)
        if report.claims[key].direct_basis != "none":
            continue
        for sid in report.claims[key].supporting_steps:
            steps.add(sid)
            stack.extend(graph.steps[sid].inputs)
    return {"claims": sorted(claims), "steps": sorted(steps)}


def compile_space(graph, engine, target, roots):
    query = ScenarioQuery(
        target=target,
        assume=sorted(graph.steps.keys() & engine._eligible),
        candidates=roots,
        explain=False,
        timeout_ms=60000,
    )
    result = engine.robust(query)
    if not result.complete:
        raise RuntimeError(result.partial)
    for witness in result.witnesses.values():
        witness.replay(engine)
    space = Space(engine, query)
    return result, space, space.compile(Budget(60000))


def minimum(sym):
    """One minimum cardinality witness, with deterministic tie-breaking."""
    first = sym.cheapest("in", dict.fromkeys(sym.vars, 1))
    if first is None:
        return None
    price = len(first)
    if price == 0:
        return []
    solver = sym.solver(sym.predicates["in"])
    weighted = [(v, 1) for v in sym.vars.values()]
    if sym.budget.check(solver, z3.PbLe(weighted, price - 1)):
        raise RuntimeError("Cheaper witness exists")
    solver.add(z3.PbEq(weighted, price))
    # Prefer earlier IDs only within the tied minimum. No importance ranking.
    keys = []
    for k, v in sorted(sym.vars.items()):
        if sym.budget.check(solver, v):
            keys.append(k)
            solver.add(v)
            if len(keys) == price:
                break
        else:
            solver.add(z3.Not(v))
    if len(keys) != price:
        raise RuntimeError("Minimum changed")
    return keys


def stress(graph, engine=None, target=None):
    target = target or graph.thesis
    engine = engine or Analyzer(graph, timeout_ms=60000)
    leaves = set(inputs_only(graph, target))
    roots = sorted(leaves & engine._eligible)
    positive = positive_ancestors(graph, target)
    steps = graph.steps.keys() & engine._eligible
    pools = {
        "grounds": sorted(positive.intersection(roots)),
        "all": roots,
        "stated": [k for k in roots if graph.claims[k].origin == "stated"],
    }
    record = {
        "target": target,
        "unreviewed": engine.evaluate(explore=False).claims[target].status,
        "roots": roots,
        "withheld_roots": sorted(leaves - set(roots)),
        "withheld_steps": sorted(graph.steps.keys() - steps),
        "possible_support": sorted(positive),
        "settings": {},
    }
    for key, grants in pools.items():
        report = engine.evaluate(assume=steps.union(grants), explore=False)
        record["settings"][key] = {
            "grants": grants,
            "status": report.claims[target].status,
            "objections": [o for o, row in report.objections.items() if row.status == "active"],
        }
    result, space, sym = compile_space(graph, engine, target, roots)
    record["coverage"] = result.coverage
    record["possible_labels"] = sorted(result.witnesses)
    best = minimum(sym)
    if (best is None) != ("in" not in result.witnesses):
        raise RuntimeError("Wrong coverage")
    if best is not None:
        report = space.scenario(best).replay(engine)
        if report.claims[target].label != "in":
            raise RuntimeError("Invalid winning witness")
        record["minimum"] = best
        record["path"] = support_path(graph, report, target)
        record["mandatory"] = sym.mandatory("in", best).model_dump()
        for k in best:
            if space.scenario(set(best) - {k}).replay(engine).claims[target].label == "in":
                raise RuntimeError("Withdrawal failed")
        # Individually remove each rule while all other rules stay available.
        # The first result concerns one minimum case. The second asks whether
        # ANY combination of roots can recover the target without this rule.
        local = []
        global_cuts = []
        for sid in sorted(steps):
            trial = engine.evaluate(assume=(steps - {sid}).union(best), explore=False)
            if trial.claims[target].label == "in":
                continue
            local.append(sid)
            alt = engine.robust(
                target=target,
                candidates=roots,
                assume=sorted(steps - {sid}),
                explain=False,
                timeout_ms=60000,
            )
            if not alt.complete:
                raise RuntimeError(alt.partial)
            if "in" not in alt.witnesses:
                global_cuts.append(sid)
            else:
                alt.witnesses["in"].replay(engine)
        record["critical_in_minimum"] = local
        record["critical_across_roots"] = global_cuts
    return record


if __name__ == "__main__":
    import sys

    from archive import responses
    from cached import memoize_locations
    from sources import PRIVATE, save

    with memoize_locations():
        for key in sys.argv[1:]:
            graph = responses(key, "A", capture=True).argument
            result = stress(graph)
            print(
                key,
                graph.thesis,
                len(result["roots"]),
                {k: v["status"] for k, v in result["settings"].items()},
                result["coverage"],
                result.get("minimum"),
                result.get("mandatory"),
                result.get("critical_across_roots"),
                flush=True,
            )
            save(PRIVATE / "stress" / f"{key}-A.json", result)
