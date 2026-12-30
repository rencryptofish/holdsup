"""Prepare and score the same three-candidate procedure on Arg-Microtexts Part 2."""

from __future__ import annotations

import argparse
import hashlib
from collections import Counter
from pathlib import Path

from contrast_scores import _summary
from prepare import ROOT, WORK, as_argument, prepare, read, save, segments, unique_graphs
from roles import corpus_slice

from extended import align, subset  # isort: skip
from transfer import run  # isort: skip


def readings():
    prior = read(ROOT / "research/ensemble/predictions.json")["relations"]["new"]
    independent = read(ROOT / "research/ensemble/replication-predictions.json")["answers"][
        "new"
    ]["independent"]
    return {
        "ensemble": prior["selected"]["i_stage2"],
        "draft": prior["readings"]["i"],
        "independent": independent,
    }


def merged_readings():
    prior = read(ROOT / "research/ensemble/predictions.json")["relations"]["extra"]
    return {
        "ensemble": prior["selected"]["i_stage2"],
        "draft": prior["readings"]["i"],
        "independent": prior["readings"]["l"],
    }


def compare(folder, roots, models):
    rows = {}
    assert len(roots) == (23 if folder.name == "merged" else 114) and all(
        v.keys() == roots.keys() for v in models.values()
    )
    for k, root in roots.items():
        units = segments(root)
        graphs = {r: as_argument(units, *g) for r, g in unique_graphs(models, k).items()}
        rows[k] = prepare(folder, k, graphs, both=True)
    save(folder / "prepared.json", rows)
    print(len(rows), "items")
    print("questions per item", dict(Counter(r["questions"] for r in rows.values())))


def evaluate(folder, roots, models):
    review = folder / "review.json"
    rows = read(review)["rows"]
    roles = read(folder.parent / "roles/predictions.json")
    assert rows.keys() == roots.keys()
    for field in ("choice", "choice_without_direct"):
        models[field] = {k: models[rows[k][field]][k] for k in roots}
    models["combined"] = {
        k: roles["second-" + k]["selected"]
        if roles["second-" + k]["status"] == "revised"
        else models["choice"][k]
        for k in roots
    }
    runs = {}
    for variant, v in models.items():
        runs[variant] = run(roots, v)
        print(variant, runs[variant].summary.score, flush=True)
    by_passage = {}
    oracle = {}
    for k in roots:
        passes = {
            v: runs[v].cases[k].passed.count for v in ("ensemble", "draft", "independent")
        }
        oracle[k] = models[max(passes, key=passes.get)][k]
        by_passage[k] = {
            "passes": passes,
            "status": rows[k]["status"],
            "total": runs["ensemble"].cases[k].passed.total,
            "delta": runs["choice"].cases[k].passed.count - passes["ensemble"],
        }
    models["oracle"] = oracle
    runs["oracle"] = run(roots, oracle)
    assert len({v.suite_revision for v in runs.values()}) == 1
    assert all(not r.summary.invalid and not r.summary.missing for r in runs.values())
    assert runs["ensemble"].summary.probes.total == 6153
    save(
        folder / "scores.json",
        {
            "review_sha256": hashlib.sha256(review.read_bytes()).hexdigest(),
            "suite_revision": runs["ensemble"].suite_revision,
            "summary": {
                n: _summary(r, roots, models[n], runs["ensemble"], models["ensemble"])
                for n, r in runs.items()
            },
            "cases": by_passage,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "score"])
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--merged", action="store_true")
    args = parser.parse_args()
    if args.merged:
        if args.action != "prepare":
            parser.error("use paths.py to score the merged comparison")
        corpus = subset(args.work / "arg-microtexts-part2", "multiple")
        compare(
            args.work / "merged", {k: align(g) for k, g in corpus.items()}, merged_readings()
        )
        raise SystemExit
    (compare if args.action == "prepare" else evaluate)(
        args.work / "second", corpus_slice(args.work / "arg-microtexts-part2"), readings()
    )
