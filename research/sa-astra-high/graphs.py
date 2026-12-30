"""Export the actual package frameworks and check the offline viewer against Python."""

from __future__ import annotations

import argparse
import json
import random
import subprocess

from archive import decode, responses
from cached import memoize_locations
from sources import HERE, NAMES, PRIVATE, read, save, source
from stress import inputs_only

from holdsup import Analyzer, PassagePatch, check_grounding


def location(key, offset):
    start = 0
    for page in NAMES if key == "series" else (key,):
        text = source(page).text
        n = offset - start
        if 0 <= n < len(text):
            return page, text.count("\n", 0, n) + 1
        start += len(text) + 2
    raise ValueError(offset)


def compile_graph(key, g, engine):
    claims = {}
    for cid, row in check_grounding(g).items():
        src, ln = location(key, row.start) if row.start is not None else (key, None)
        claims[cid] = {
            "page": src,
            "line": ln,
            "location": row.location,
            "issues": [i.model_dump() for i in row.issues],
            "degree": g.claims[cid].meaning.modality if g.claims[cid].meaning else None,
        }
    return {
        "claims": claims,
        "thesis": g.thesis,
        "steps": {
            sid: {
                "conclusion": s.conclusion,
                "premises": s.premises,
                "backing": s.backing,
                "rule": bool(s.warrant_quote),
            }
            for sid, s in g.steps.items()
        },
        "objections": {
            k: v.model_dump(exclude_none=True, include={"by", "kind", "target", "via"})
            for k, v in g.objections.items()
        },
        "roots": sorted(set(inputs_only(g)) & engine._eligible),
        "attackers": {k: sorted(v) for k, v in engine._graph.attackers().items()},
        "disabled": sorted(engine._disabled),
        "eligible": sorted(engine._eligible),
        "gates": engine._gates,
        "inactive": sorted(engine._inactive),
    }


def trials(engine, g, case, plus):
    keys = set(engine._eligible)
    steps = g.steps.keys() & keys
    grants = [
        set(),
        steps,
        keys,
        keys & set(inputs_only(g)),
        (keys & set(inputs_only(g))) | steps,
    ]
    if not plus:
        current = case.readings[case.selected]
        grants.extend(
            (steps | set(t.grants))
            for t, label in zip(current.tests, current.observed, strict=True)
            if label
        )
    if g.thesis == "realism":
        special = (
            read(HERE / "sensitivity.json")
            if (HERE / "sensitivity.json").exists()
            else read(PRIVATE / "sensitivity.json")
        )
        for item in special["cases"]:
            grants.append(set(item["grants"]) | (steps - set(item["withdrawn_steps"])))
            if plus:
                grants.append(grants[-1] | set(plus))
    if plus:
        for item in read(HERE / "assumptions.json")["targets"].values():
            if item["minimum"]:
                grants.append(steps | set(item["minimum"]))
    rng = random.Random(63042)
    for p in (0.1, 0.3, 0.5, 0.7, 0.9):
        for _ in range(8):
            grants.append({k for k in sorted(keys) if rng.random() < p})
    result = []
    for assumed in grants:
        report = engine.evaluate(assume=assumed, explore=False)
        result.append(
            {
                "grants": sorted(assumed),
                "actual": {
                    "claims": {k: v.status for k, v in report.claims.items()},
                    "steps": {k: v.label for k, v in report.steps.items()},
                    "objections": {k: v.status for k, v in report.objections.items()},
                },
            }
        )
    return result


def run(key):
    case = responses(key, "A", capture=False)
    g = case.argument
    versions = [(key, g, [])]
    if key == "series":
        review = read(HERE / "assumptions.json")
        patch = PassagePatch.model_validate(decode(review["answer"], source("series").text))
        edited = patch.apply(g)
        versions.append(("bridges", edited, review["additional"]))
    for name, graph, extra in versions:
        engine = Analyzer(graph, timeout_ms=60000)
        node = compile_graph(key, graph, engine)
        cases = trials(engine, graph, case, extra)
        subprocess.run(
            ["node", str(HERE / "check_live.cjs")],
            input=json.dumps({"graph": node, "trials": cases}),
            check=True,
            text=True,
        )
        node["checks"] = len(cases)
        node["tests"] = (
            [
                {"grants": t.grants, "predicted": t.expected, "observed": observed}
                for t, observed in zip(
                    case.readings[case.selected].tests,
                    case.readings[case.selected].observed,
                    strict=True,
                )
                if observed is not None
            ]
            if not extra
            else []
        )
        save(PRIVATE / "compiled" / f"{name}.json", node)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("keys", nargs="*")
    args = cli.parse_args()
    for name in args.keys or ("series", *NAMES):
        if name not in (*NAMES, "series"):
            raise ValueError(name)
        with memoize_locations():
            run(name)
