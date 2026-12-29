"""Minimal contrasts on new, invented texts. Separate from counterfactual fidelity v1."""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from score import read_seal

from holdsup import parse_relations

GROUPS = [
    (
        "Lee may enter if {condition}.",
        "Lee has a pass.",
        "Lee has a wristband.",
        "both the pass and the wristband are present",
        "either the pass or the wristband is present",
    ),
    (
        "Our trip can go ahead now that {condition}.",
        "The bus has been booked.",
        "The driver has been hired.",
        "both conditions have been met",
        "at least one condition has been met",
    ),
    (
        "The exhibit can open because {condition}.",
        "The curator is available.",
        "The director is available.",
        "both officers can attend",
        "one officer is enough",
    ),
    (
        "The new branch meets the grant requirement because {condition}.",
        "It runs a reading club.",
        "It has a lending program.",
        "the rules require both services",
        "either service qualifies",
    ),
    (
        "We can run the show because {condition}.",
        "The school offered a stage.",
        "The hall offered a sound system.",
        "we needed both offers",
        "either offer would have been enough",
    ),
    (
        "The inspection should pass because {condition}.",
        "The lights work.",
        "The bells work.",
        "both checks were mandatory and both succeeded",
        "one successful check is sufficient",
    ),
]
ATTACKS = [
    (
        "We should buy the used piano.",
        "It is costly to move.",
        "The seller just confirmed there is no moving cost.",
        "The movers charge a lot, but a donor will pay them.",
    ),
    (
        "We should hire the new tutor.",
        "She only teaches on Mondays.",
        "She has now confirmed that she teaches on Saturdays too.",
        "Mondays are the only days we need a tutor anyway.",
    ),
    (
        "We should keep the train stop.",
        "It delays the train.",
        "The timetable shows that the stop creates no delay at all.",
        "Even with that delay the train arrives in time for every connection.",
    ),
    (
        "We should use the back room.",
        "It is too dark.",
        "The new windows make it the brightest room here.",
        "Darkness is just what we want for a film screening.",
    ),
]
TARGETS = [
    (
        "We should have a picnic.",
        "We will have to rent a tent.",
        "A local sponsor will pay the rental fee.",
        "Eating outdoors is fun.",
    ),
    (
        "We should invite the choir.",
        "There is no stage for the singers.",
        "The singers prefer to perform among the audience anyway.",
        "Our guests love their songs.",
    ),
    (
        "We should reopen the cafe.",
        "The furniture needs repair.",
        "That repair is covered by our warranty.",
        "The neighborhood needs a meeting place.",
    ),
    (
        "We should extend the trail.",
        "It will need new signs.",
        "That is no obstacle because we have spare signs.",
        "A longer route would attract visitors.",
    ),
]


def cases():
    for kind, rows in (("group", GROUPS), ("attack", ATTACKS), ("target", TARGETS)):
        for i, row in enumerate(rows):
            for variant in (0, 1):
                if kind == "group":
                    main, p, q, joint, single = row
                    text = [main.format(condition=single if variant else joint), p, q]
                    moves = ["2>1", "3>1"] if variant else ["2+3>1"]
                else:
                    main, objection, a, b = row
                    text = [main, objection, b if variant else a]
                    moves = [
                        "2!1",
                        ("3~2" if kind == "attack" else "3>1")
                        if variant
                        else ("3!2" if kind == "attack" else "3~2"),
                    ]
                order = [(1, 2, 3), (2, 3, 1), (2, 1, 3)][i % 3]
                renumber = str.maketrans(
                    "123", "".join(str(order.index(j) + 1) for j in (1, 2, 3))
                )
                units = {str(k): text[j - 1] for k, j in enumerate(order, 1)}
                code = parse_relations(
                    units, ("1 " + " ".join(moves)).translate(renumber)
                ).code()
                key = hashlib.sha256(json.dumps(units).encode()).hexdigest()[:16]
                yield key, units, code, kind, i, variant


def exported():
    return {k: u for k, u, *_ in sorted(cases())}


def measure(batch):
    matches = defaultdict(list)
    counts = Counter()
    for key, units, code, kind, i, variant in cases():
        guess = batch.get(key)
        try:
            graph = parse_relations(units, guess)
        except ValueError:
            graph = None
        exact = graph is not None and graph.code() == code
        counts["missing_or_invalid"] += graph is None
        counts["exact"] += exact
        matches[kind, i].append(exact)
        if kind == "group" and graph and graph.thesis == int(code[0]):
            linked = any(len(m.sources) > 1 for m in graph.moves)
            counts["spurious_merges"] += bool(variant and linked)
            counts["spurious_splits"] += bool(not variant and not linked)
    return {
        **counts,
        "both_correct": sum(all(results) for results in matches.values()),
        "by_pair_type": {
            kind: sum(all(results) for (k, _), results in matches.items() if k == kind)
            for kind in ("group", "attack", "target")
        },
    }


def score(directory):
    manifest, batches, _ = read_seal(directory, exported())
    return {
        "scope": "Authored minimal contrasts, exact graph agreement on both variants",
        "pairs": {"group": len(GROUPS), "attack": len(ATTACKS), "target": len(TARGETS)},
        "arguments": len(exported()),
        "config": manifest["config"],
        "usage": manifest["usage"],
        "submissions": manifest["submissions"],
        "arms": {k: measure(batch) for k, batch in batches.items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--export", action="store_true")
    action.add_argument("--score", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            exported() if args.export else score(args.score), indent=2, ensure_ascii=False
        )
    )
