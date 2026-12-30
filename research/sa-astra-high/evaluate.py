"""Replay the transcripts and compare conditional behavior across independent extractions."""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import nullcontext
from itertools import combinations, permutations

from archive import responses
from cached import memoize_locations
from packets import ARMS
from sources import HERE, NAMES, PRIVATE, digest, read, save
from stress import incoming, stress

from holdsup import (
    Analyzer,
    check_grounding,
    check_warrants,
    compare_rule_roles,
    review_passages,
    suggest_passage_edits,
)


def plan(reading, engine=None):
    if not reading:
        return None
    g = reading.argument
    internal = incoming(g)
    checks = []
    for test, label in zip(reading.tests, reading.observed, strict=True):
        direct = set(test.grants)
        rec = {
            "grants": test.grants,
            "expected": test.expected,
            "observed": label,
            "intermediate": sorted(direct.intersection(internal)),
        }
        if engine and label is not None:
            steps = set(g.steps)
            replay = engine.evaluate(assume=steps | direct, explore=False)
            if replay.verdict != label:
                raise RuntimeError("Check did not replay")
            rec["without_intermediate"] = engine.evaluate(
                assume=steps | (direct - internal.keys()), explore=False
            ).verdict
            rec["withdrawals"] = {
                cid: engine.evaluate(assume=steps | (direct - {cid}), explore=False).verdict
                for cid in sorted(direct)
            }
        checks.append(rec)
    return {"issues": reading.issues, "checks": checks}


def summarize(key, arm, capture):
    result = responses(key, arm, capture=capture)
    checked = arm != "dependencies"
    if checked:
        chosen = result.selected
        graph = result.argument
    else:
        chosen = (
            "M" if result.readings.get("M") else ("D" if result.readings.get("D") else None)
        )
        graph = result.readings[chosen] if chosen else None
    details = {
        "calls": [
            {
                "task": call.task,
                "error": call.error,
                "prompt_sha256": call.prompt_sha256,
                "answer_sha256": digest(call.completion.text),
            }
            for call in result.calls
        ],
        "selected": chosen,
    }
    if checked:
        details["consistent"] = result.consistent
        details["draft"] = plan(result.readings.get("D"))
    if graph is None:
        return details, None
    engine = Analyzer(graph, timeout_ms=60000)
    if checked:
        selected = result.readings[chosen]
        details.update(interpretation=selected.interpretation, tests=plan(selected, engine))
    else:
        draft = result.readings["D"]
        details["certainty_changes"] = [
            cid for cid, v in graph.claims.items() if v.meaning != draft.claims[cid].meaning
        ]
    ground = check_grounding(graph)
    warrants = check_warrants(graph)
    suggestions = suggest_passage_edits(graph, include_rules=True).suggestions
    details.update(
        thesis=graph.thesis,
        counts={
            "claims": len(graph.claims),
            "steps": len(graph.steps),
            "objections": len(graph.objections),
            "stated": sum(v.origin == "stated" for v in graph.claims.values()),
            "explicit_rules": sum(bool(s.warrant_quote) for s in graph.steps.values()),
            "modality": sum(
                bool(c.meaning and c.meaning.modality) for c in graph.claims.values()
            ),
        },
        location=dict(Counter(row.location for row in ground.values())),
        flagged={
            cid: [item.model_dump() for item in v.issues]
            for cid, v in (ground | warrants).items()
            if v.issues
        },
        withheld=[cid for cid, v in ground.items() if v.blocked],
        edits=[
            item.model_dump(exclude={"cue", "original_speaker"}, exclude_none=True)
            for item in suggestions
        ],
        detached=sorted(
            (graph.claims.keys() | graph.steps.keys())
            - engine._ancestors(include_inactive=True)
        ),
        stress=stress(graph, engine),
    )
    return details, graph


def fingerprints(graph):
    grounded = check_grounding(graph)
    spans = {cid: (v.start, v.end) for cid, v in grounded.items() if v.location == "unique"}
    arcs = {
        (spans[x], spans[s.conclusion])
        for s in graph.steps.values()
        if s.conclusion in spans
        for x in s.inputs
        if x in spans
    }
    # Compare support groups only when all endpoints are uniquely anchored.
    groups = {
        (
            tuple(sorted(spans[x] for x in s.premises)),
            tuple(sorted(spans[x] for x in s.backing)),
            spans[s.conclusion],
        )
        for s in graph.steps.values()
        if s.conclusion in spans and set(s.inputs) <= spans.keys()
    }
    return {
        "spans": set(spans.values()),
        "arcs": arcs,
        "groups": groups,
        "thesis": spans.get(graph.thesis),
    }


def overlap(a, b):
    return {"left": len(a), "right": len(b), "common": len(a & b), "union": len(a | b)}


def compare(graphs):
    panel = {k: graphs[k] for k in ("A", "B", "C") if k in graphs}
    record = {
        "checked_panel": review_passages({"readings": panel}).model_dump()
        if len(panel) == 3
        else None,
        "pairs": {},
        "rule_changes": [],
    }
    fingerprints_by_arm = {k: fingerprints(g) for k, g in graphs.items()}
    for left, right in combinations(graphs, 2):
        a, b = (fingerprints_by_arm[arm] for arm in (left, right))
        row = {k: overlap(a[k], b[k]) for k in ("spans", "arcs", "groups")}
        shared = a["spans"] & b["spans"]
        row["shared_endpoints"] = overlap(
            *({edge for edge in x["arcs"] if set(edge) <= shared} for x in (a, b))
        )
        row["same_thesis_span"] = a["thesis"] is not None and a["thesis"] == b["thesis"]
        record["pairs"][f"{left}/{right}"] = row
    for left, right in permutations(graphs, 2):
        for row in compare_rule_roles(graphs[left], graphs[right]):
            record["rule_changes"].append(
                {"warrant_in": left, "premise_in": right, **row.model_dump(exclude={"quote"})}
            )
    return record


def evaluate(key, arms, capture):
    graphs = {}
    output = {"readings": {}}
    for arm in arms:
        row, g = summarize(key, arm, capture)
        output["readings"][arm] = row
        if g:
            graphs[arm] = g
        print(
            key,
            arm,
            row.get("counts", {}).get("claims"),
            "claims",
            len(row.get("stress", {}).get("minimum", [])),
            "min",
            len(row.get("withheld", [])),
            "blocked",
            flush=True,
        )
    if len(graphs) > 1:
        output["comparison"] = compare(graphs)
    return output


def record(key, arms, capture, overwrite):
    row = evaluate(key, arms, capture)
    if tuple(arms) == (ARMS[:3] if key == "series" else ARMS):
        path = HERE / "results" / f"{key}.json"
        if overwrite:
            save(path, row)
        elif read(path) != row:
            raise ValueError(f"Replay differs for {key}")
        print(key, "recorded" if overwrite else "verified", flush=True)
    else:
        save(PRIVATE / "interim" / (key + "-" + "-".join(arms) + ".json"), row)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pages", nargs="*")
    cli.add_argument("--arms", nargs="+", choices=ARMS, default=ARMS)
    cli.add_argument(
        "--capture",
        action="store_true",
        help="Save the completed responses from private packets",
    )
    cli.add_argument(
        "--write", action="store_true", help="Write results instead of checking them"
    )
    cli.add_argument(
        "--uncached",
        action="store_true",
        help="Use the package's original quote lookup each time",
    )
    args = cli.parse_args()
    for name in args.pages or (*NAMES, "series"):
        if name not in (*NAMES, "series"):
            raise ValueError("Unknown page")
        with nullcontext() if args.uncached else memoize_locations():
            record(
                name,
                [a for a in args.arms if name != "series" or a != "dependencies"],
                args.capture,
                args.write,
            )
