"""Check both review depths using only archived model outputs. No external data."""

from __future__ import annotations

import argparse
import re
from collections import Counter

from reproduce import HERE, formatted, load, require_same

from holdsup import extract_ensemble

ROLES = {
    "analogy": "b",
    "independent": "a",
    "revision": "x",
    "dialogue": "c",
    "skeptic": "d",
    "adjudicate": "r",
}


def placeholders(codes):
    """The selector uses unit IDs. Stand-ins suffice for these saved completions."""
    return {
        k: {v: f"Unit {v}." for v in sorted(set(re.findall(r"[0-9]+", code)), key=int)}
        for k, code in codes.items()
    }


def replay_one(units, draft, answers, second_pass):
    # Follow the requests actually emitted. Never provide a skipped reply.
    job = {
        "units": units,
        "draft": draft,
        "responses": {},
        "second_pass": second_pass,
        "skip_decided": True,
    }
    while True:
        run = extract_ensemble(job)
        if not run.pending:
            break
        if set(run.pending) & job["responses"].keys():
            raise ValueError("repeated question during offline replay")
        job["responses"].update({name: answers[name] for name in run.pending})
    if run.fallback and any(call.error for call in run.calls):
        raise ValueError("reader failed in the archive")
    return run


def check(saved, anchor, depth):
    votes = saved["readings"]
    targets = saved["selected"][f"{anchor}_stage{depth}"]
    units = placeholders(votes[anchor])
    cost, skipped = Counter(), Counter()
    for k, source in units.items():
        replies = {role: votes[letter][k] for role, letter in ROLES.items()}
        run = replay_one(source, votes[anchor][k], replies, depth == 2)
        require_same(run.selected, targets[k], "different graph after short circuit")
        if depth == 2:
            require_same(
                run.consensus.selected,
                saved["selected"][f"{anchor}_stage1"][k],
                "first pass changed",
            )
        cost.update(call.task for call in run.calls)
        skipped.update(run.skipped)
    count = len(units)
    full = saved["usage"][anchor]["additional_readings"] if depth == 2 else 3 * count
    require_same(cost.total() + skipped.total(), full, "inconsistent cost accounting")
    return {
        "same_selections": count,
        "ordinary_readings": full,
        "short_circuit_readings": cost.total(),
        "used": dict(cost),
        "skipped": dict(skipped),
    }


def verify(archive):
    return {
        split: {
            f"{anchor}_stage{depth}": check(saved, anchor, depth)
            for anchor in saved["usage"]
            for depth in (1, 2)
        }
        for split, saved in archive["relations"].items()
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = verify(load(HERE / "predictions.json"))
    if args.json:
        print(formatted(result), end="")
    else:
        require_same(result, load(HERE / "efficiency.json"), "different costs")
        for split, rows in result.items():
            for name, row in rows.items():
                print(
                    f"{split} {name} verified, {row['same_selections']} identical selections, "
                    f"{row['ordinary_readings']} → {row['short_circuit_readings']} readings"
                )
