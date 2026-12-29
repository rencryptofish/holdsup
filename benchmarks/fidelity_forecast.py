"""Separate graph regression on all 12 switches of the archived forecast.

Evaluate the checked graph against explicit Boolean conditions for each live
route and each blocker. The closed-form expectations use no HoldsUp solver.
This test assumes the supplied reading and does not measure essay extraction.
"""

import json
import runpy
from itertools import combinations
from pathlib import Path

from holdsup import Analyzer, SourcePack

STUDY = Path(__file__).resolve().parents[1] / "research" / "sa-2026-12-28"
KEYS = (
    "sustain",
    "deploy",
    "compress",
    "leap",
    "transfer",
    "autonomy",
    "start",
    "expand",
    "triple",
    "finish",
    "data_wall",
    "serial_limit",
)


def engine():
    data = runpy.run_path(str(STUDY / "replay.py"))
    arg, review = data["checked_inputs"](data["read"](STUDY / "extension.json"))
    return Analyzer(
        arg,
        review,
        sources=SourcePack.from_json((STUDY / "timeline.sources.json").read_bytes()),
        as_of="2026-12-28",
        options={"require_bound": True},
    )


def expected(grants):
    """Hand-written consequences of the archived review, including latent routes."""
    growth = "sustain" in grants and "data_wall" not in grants
    expert = growth and "transfer" in grants
    agent = growth and "autonomy" in grants
    direct = expert and agent
    early = "start" in grants
    near = growth and early and "expand" in grants
    triple = near and "triple" in grants
    later = triple and "finish" in grants
    fleet = (direct or later) and "deploy" in grants
    fast = fleet and "compress" in grants and "serial_limit" not in grants
    forecast = fast and "leap" in grants
    active = {
        "add_bands": True,
        "count_slots": True,
        "sustain": growth,
        "transfer": expert,
        "autonomy": agent,
        "substitution": direct,
        "ahead": direct,
        "start": early,
        "expand": near,
        "triple": triple,
        "finish": later,
        "deploy": fleet,
        "compress": fast,
        "leap": forecast,
    }
    blockers = {"evaluation_scope", "level_mismatch"}
    if "data_wall" in grants:
        blockers.add("data_constraint")
    if "serial_limit" in grants:
        blockers.add("critical_path")
    return (
        "conditional" if forecast else "unsupported",
        frozenset(k for k, enabled in active.items() if enabled),
        frozenset(blockers),
    )


def observed(model, grants):
    report = model.evaluate(assume=grants, explore=False)
    return (
        report.verdict,
        frozenset(s for c in report.claims.values() for s in c.supporting_steps),
        frozenset(k for k, obj in report.objections.items() if obj.status == "active"),
    )


def summarize():
    model = engine()
    targets, actual = {}, {}
    single = joint = matches = decisive = static = alternate = 0
    examples = []
    for bits in range(1 << len(KEYS)):
        mask = [1 << i for i in range(len(KEYS)) if bits & (1 << i)]
        grants = {key for i, key in enumerate(KEYS) if bits & (1 << i)}
        before = targets[bits] = expected(grants)
        actual[bits] = observed(model, grants)
        if before != actual[bits] and len(examples) < 5:
            examples.append(sorted(grants))
        afters = [bits ^ flag for flag in mask]
        single += len(afters)
        for i, j in combinations(mask, 2):
            end = bits ^ i ^ j
            if (
                before[0] == targets[bits ^ i][0] == targets[bits ^ j][0] == "conditional"
                and targets[end][0] == "unsupported"
            ):
                afters.append(end)
                joint += 1
        for end in afters:
            after = targets[end]
            matches += before == actual[bits] and after == actual[end]
            decisive += before[0] != after[0]
            static += before == after
            alternate += before[0] == after[0] and before != after
    return {
        "scope": "Fixed forecast graph and review. No text extraction.",
        "situations": len(actual),
        "single_removals": single,
        "minimal_joint_losses": joint,
        "decisive": decisive,
        "stable_verdict_changed_support_or_objections": alternate,
        "unchanged": static,
        "correct_pairs": matches,
        "errors": examples,
    }


if __name__ == "__main__":
    result = summarize()
    print(json.dumps(result, indent=2))
    if result["errors"]:
        raise SystemExit(1)
