"""Development-only ranking experiment. See review.md for the simulated answer policy."""

import argparse
import json
from collections import Counter
from fractions import Fraction
from functools import cache
from pathlib import Path
from statistics import mean
from xml.etree import ElementTree

from diagnose import (
    DEV,
    as_argument,
    candidates,
    corpus_paths,
    encode,
    evaluate,
    predicted,
    reference,
    signature,
    unit_symbols,
)

from holdsup import Analyzer
from holdsup._counterfactual import observed, trace


def rank(key, answer):
    root, m = predicted(answer)
    units = unit_symbols(sorted({root} | {x for g in m for x in g}), key)
    leaves = sorted(units.keys() - {root} - {d for op, d in m.values() if op == ">"})
    graphs = [m] + [
        predicted(s)[1] for s, tags in candidates(units, root, m) if "one_link" in tags
    ]

    def replay(graph):
        a = as_argument(units, root, graph)
        engine = Analyzer(a, {"assumptions": list(a.steps)})
        names = {i: i for i in a.claims.keys() | a.steps.keys()}
        values = {}
        for b in range(1 << len(leaves)):
            grants = [x for i, x in enumerate(leaves) if b & (1 << i)]
            f = observed(engine.evaluate(assume=grants, explore=False))
            values[b] = f.verdict, tuple(trace(a, f, names).reasons)
        return [
            (v, values[b ^ (1 << i)])
            for b, v in values.items()
            for i in range(len(leaves))
            if b & (1 << i)
        ]

    pairs = list(map(replay, graphs))
    by = {g: [i for i, a in enumerate(graphs) if a[g] != m[g]] for g in m}
    queries = {"random": list(m), "root": [g for g in m if m[g][1] == root]}
    automatic = {"original": 0}
    flips = []
    toggle = []
    for g, (op, d) in m.items():
        if op in "!~" and d != root:
            alt = m | {g: ("!" if op == "~" else "~", d)}
            toggle.append(next(i for i in by[g] if signature(graphs[i]) == signature(alt)))
    for name in ["verdict", "path"]:
        obs = [[(a[0], b[0]) if name == "verdict" else (a, b) for a, b in run] for run in pairs]
        votes = [Counter(col) for col in zip(*obs, strict=True)]

        agreement = [sum(c[o] for c, o in zip(votes, row, strict=True)) for row in obs]
        automatic[name] = agreement.index(max(agreement))
        changes = [sum(a != b for a, b in zip(obs[0], other, strict=True)) for other in obs]
        scores = {
            g: mean(Fraction(changes[i], len(obs[0])) for i in ids) for g, ids in by.items()
        }
        queries[name] = [g for g, x in scores.items() if x == max(scores.values())]
        flips.append(sum(changes[i] > 0 for i in toggle))
    return root, graphs, by, queries, automatic, flips


def evaluate_policy(k, p, plan):
    root, graphs, by, queries, automatic, _ = plan
    xml = ElementTree.parse(p).getroot()
    gold = signature(reference(xml)[1])

    @cache
    def score(i):
        s = encode(root, graphs[i])
        return evaluate({k: xml}, {k: s}, "development").summary.score

    def review(g):
        i = next(
            (i for i in by[g] if any(a[0] == g and a in gold for a in signature(graphs[i]))),
            0,
        )
        return score(i)

    scores = {"auto_" + name: score(i) for name, i in automatic.items()}
    scores.update({name: mean(map(review, q)) for name, q in queries.items()})
    return scores


def main(corpus):
    plans = {k: rank(k, s) for k, s in json.loads(DEV.read_text()).items()}
    print(
        "moves and edits",
        sum(len(p[2]) for p in plans.values()),
        sum(len(p[1]) - 1 for p in plans.values()),
    )
    print(
        "rebut/undercut differences",
        list(map(sum, zip(*(p[5] for p in plans.values()), strict=True))),
    )
    scores = {}
    for k, p in corpus_paths(corpus, "development").items():
        scores[k] = evaluate_policy(k, p, plans[k])
    for name in next(iter(scores.values())):
        print(name, round(100 * mean(s[name] for s in scores.values()), 3))
    delta = [s["path"] - s["random"] for s in scores.values()]
    print(
        "path minus random excluding strongest win",
        100 * (sum(delta) - max(delta)) / (len(delta) - 1),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    main(parser.parse_args().corpus)
