"""Reproduce the two exploratory policy grids on the development collections.

The entire column of submissions for a policy is fixed before scoring. Only the
research scorer sees references. The package and the policy never see them.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from functools import cache
from itertools import combinations
from pathlib import Path

from blind import digest
from folds import label
from reproduce import HERE, formatted, load, measure, require_same, roots_for, segments

from holdsup import consensus_relations

COLUMNS = [
    "macro_percent",
    "exact_graphs",
    "decisive_correct",
    "false_support",
    "verdict_percent",
]


def propose(units, readings, anchor):
    """All choices for one text, from blinded readings only."""
    draft = readings[anchor]

    @cache
    def vote(panel):
        result = consensus_relations(units, panel)
        if result.truncated:
            raise ValueError("unexpected cutoff in the search")
        return result.selected

    @cache
    def rate(candidate):
        if draft == candidate:
            return 0
        # Two identical votes force the whole candidate. This evaluates a change
        # against the *original* draft even on the second pass. Reuse it across
        # all policies proposing that same graph.
        comparison = consensus_relations(
            units, [draft, candidate, candidate], max_new_acceptance=1
        )
        if comparison.truncated or comparison.proposed != candidate:
            raise ValueError("failed to evaluate proposal")
        check = comparison.acceptance
        return check.rate if check.rate is not None else float("inf")

    def guarded(candidate, limit):
        return candidate if limit is None or rate(candidate) <= limit else draft

    first = {}
    for size in (2, 4):
        for pool in combinations("bxfacdry", size):
            candidate = vote((draft, *(readings[k] for k in pool)))
            for limit in (None, 0.125, 0.25):
                first[f"{''.join(pool)}-{limit}"] = guarded(candidate, limit)

    initial = first["bx-0.25"]
    second = {"original": initial}
    for left, right in combinations("facdryjk", 2):
        key = left + right
        a, b = readings[left], readings[right]
        revised = guarded(vote((initial, a, b)), 0.25)
        second[key] = revised
        second["unanimous " + key] = revised if a == b else initial
        second["prefer " + key] = revised if readings["b"] != readings["x"] else initial
        second["stable " + key] = revised if initial == draft else initial
    return {"draft": {"base": draft}, "first": first, "second": second}


def make_summarizer(split, roots):
    # v1 macro fidelity is a mean of document scores. Run the official evaluator
    # once per distinct (document, prediction) and reuse identical results.
    @cache
    def score(k, code):
        root = roots[k]
        summary = measure(split, {k: root}, {k: code}).summary
        return (
            summary.score,
            int(code == label(root)),
            summary.decisive_recall.count,
            summary.false_support.count,
            summary.verdict_score,
        )

    def summarize(column):
        if column.keys() != roots.keys():
            raise ValueError("incomplete search submission")
        metrics = [score(k, column[k]) for k in roots]
        fidelity, exact, decisive, false, verdict = map(sum, zip(*metrics, strict=True))
        n = len(metrics)
        return [
            round(100 * fidelity / n, 3),
            exact,
            decisive,
            false,
            round(100 * verdict / n, 3),
        ]

    return summarize


def screen(split, folder, archive):
    if split not in ("old", "new"):
        raise ValueError("the reserved cases are excluded from tuning")
    roots = roots_for(split, folder)
    sources = {k: segments(root) for k, root in roots.items()}
    require_same(digest(formatted(sources).encode()), archive["source_digest"], "wrong export")
    anchors = "hi" if split == "old" else "i"
    rows = defaultdict(dict)
    for anchor in anchors:
        columns = defaultdict(lambda: defaultdict(dict))
        for k, units in sources.items():
            readings = {n: archive["readings"][n][k] for n in anchor + "bxfacdryjk"}
            for stage, choices in propose(units, readings, anchor).items():
                for name, graph in choices.items():
                    columns[stage][name][k] = graph
        for stage, chosen in (("first", "bx-0.25"), ("second", "stable dr")):
            index = 1 if stage == "first" else 2
            require_same(
                columns[stage][chosen],
                archive["selected"][f"{anchor}_stage{index}"],
                f"search and deployed selection differ for {stage}",
            )
        rows[anchor] = columns

    summarize = make_summarizer(split, roots)
    return {
        stage: {
            name: {a: summarize(rows[a][stage][name]) for a in anchors}
            for name in rows["i"][stage]
        }
        for stage in ("draft", "first", "second")
    }


def summarize_search(table):
    """Rank complete policies using the smaller improvement on the two original drafts."""
    base = table["draft"]["base"]

    def eligible(row):
        return all(row[a][2] >= base[a][2] and row[a][3] <= base[a][3] for a in "hi")

    def objective(row):
        return min(row[a][0] - base[a][0] for a in "hi")

    ranking = {}
    for stage in ("first", "second"):
        grid = {k: v for k, v in table[stage].items() if k != "original"}
        valid = [k for k, row in grid.items() if eligible(row)]
        winner = min(valid, key=lambda k: (-objective(grid[k]), k))
        ranking[stage] = {"tested": len(grid), "eligible": len(valid), "best": winner}
    return ranking


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=Path, required=True)
    parser.add_argument("--second", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    data = load(HERE / "predictions.json")["relations"]
    result = {"columns": COLUMNS}
    for split, folder in (("old", args.first), ("new", args.second)):
        result[split] = screen(split, folder, data[split])
    result["selection"] = summarize_search(result["old"])
    if args.json:
        print(formatted(result), end="")
    else:
        require_same(result, load(HERE / "search-results.json"), "search results changed")
        for name, values in result["selection"].items():
            print(f"{name} verified, {values['tested']} policies, best {values['best']}")


if __name__ == "__main__":
    main()
