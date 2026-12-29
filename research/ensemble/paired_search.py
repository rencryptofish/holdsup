"""Reproduce the matched reviewer search before the paired confirmation run."""

from __future__ import annotations

import argparse
from functools import cache
from itertools import combinations
from pathlib import Path

from blind import digest
from reproduce import HERE, formatted, load, require_same, roots_for, segments
from search import COLUMNS, make_summarizer

from holdsup import consensus_relations

ROLES = {"X": "revision", "C": "dialogue", "B": "analogy", "R": "adjudicate", "D": "skeptic"}


def earlier_readings(split):
    if split not in ("old", "new"):
        raise ValueError("the reserved cases are excluded")
    first = load(HERE / "predictions.json")["relations"][split]
    other = load(HERE / "replication-predictions.json")["answers"][split]
    data = {k: other[task] for k, task in ROLES.items()}
    data.update(first["readings"])
    data["N"] = other["draft"]
    return data, first["source_digest"]


def anchors(split):
    return "hilN" if split == "old" else "ilN"


def grid():
    for size in range(1, len(ROLES) + 1):
        for letters in combinations("".join(ROLES).lower(), size):
            panel = "".join(letters)
            for weight in (1,) if size == 1 else (1, 2, 3):
                for limit in (0.125, 0.25, None):
                    yield f"{panel}-{weight}-{limit}", panel, weight, limit


def screen(split, folder):
    data, checksum = earlier_readings(split)
    roots = roots_for(split, folder)
    units = {k: segments(root) for k, root in roots.items()}
    require_same(digest(formatted(units).encode()), checksum, "wrong source")
    summarize = make_summarizer(split, roots)

    @cache
    def vote(k, readings, weight):
        result = consensus_relations(
            units[k], readings, weights=[weight] + [1] * (len(readings) - 1)
        )
        if result.truncated:
            raise ValueError("unexpected cutoff in paired search")
        return result.selected

    @cache
    def rate(k, draft, candidate):
        if candidate == draft:
            return 0
        run = consensus_relations(units[k], [draft, candidate, candidate], max_new_acceptance=1)
        if run.truncated or run.proposed != candidate:
            raise ValueError("unexpected change while measuring proposal")
        return run.acceptance.rate if run.acceptance.rate is not None else float("inf")

    def select(k, draft, reviewers, weight, limit):
        choice = vote(k, (draft, *(data[n][k] for n in reviewers)), weight)
        return choice if limit is None or rate(k, draft, choice) <= limit else draft

    table = {"draft": {a: summarize(data[a]) for a in anchors(split)}}
    for key, letters, weight, limit in grid():
        for j in (0, 1):
            reviewers = "".join((t.upper() + t) if j else (t + t.upper()) for t in letters)
            table[f"{key}-{j}"] = {
                a: summarize(
                    {k: select(k, data[a][k], reviewers, weight, limit) for k in units}
                )
                for a in anchors(split)
            }
    return table


def ranking(tables):
    eligible = {}
    for name, *_ in grid():
        gains = []
        safe = True
        for split in ("old", "new"):
            table = tables[split]
            for j in (0, 1):
                for key in anchors(split):
                    start = table["draft"][key]
                    row = table[f"{name}-{j}"][key]
                    if row[2] < start[2] or row[3] > start[3]:
                        safe = False
                    if split == "old":
                        gains.append(row[0] - start[0])
        if safe:
            eligible[name] = round(min(gains), 2)
    return {
        "tested": len(list(grid())),
        "orders": 2,
        "eligible": len(eligible),
        "minimum_original_gains": eligible,
        "best": max(eligible, key=eligible.get),
    }


def results(tables):
    return {"columns": COLUMNS, "selection": ranking(tables), **tables}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=Path, required=True)
    parser.add_argument("--second", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    data = results({"old": screen("old", args.first), "new": screen("new", args.second)})
    if args.json:
        print(formatted(data), end="")
    else:
        require_same(data, load(HERE / "paired-search.json"), "paired search changed")
        print("Verified paired search", data["selection"]["best"])


if __name__ == "__main__":
    main()
