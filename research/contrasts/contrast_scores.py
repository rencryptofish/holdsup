"""Evaluate frozen whole-graph choices with the existing expert-relation adapter."""

from __future__ import annotations

import argparse
import hashlib
import random
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from xml.etree import ElementTree

from prepare import WORK, corpus_paths, predicted, proposals, read, save, signature

from benchmarks.fidelity_microtexts import evaluate
from benchmarks.microtexts import reference


def _paired_interval(rows, groups, *, repeats=10_000):
    rng = random.Random(1789)
    grouped = defaultdict(list)
    for key in sorted(rows):
        grouped[groups[key]].append(rows[key])
    blocks = [(sum(values), len(values)) for values in grouped.values()]
    values = []
    for _ in range(repeats):
        sample = rng.choices(blocks, k=len(blocks))
        values.append(100 * sum(x[0] for x in sample) / sum(x[1] for x in sample))
    values.sort()
    return {
        "groups": len(blocks),
        "p025": values[repeats // 40],
        "p975": values[-1 - repeats // 40],
    }


def _shape(graph):
    thesis, moves = graph
    return thesis, signature(moves)


def _summary(run, roots, submission, baseline, initial):
    s = run.summary
    diffs = {k: v.passed.rate - baseline.cases[k].passed.rate for k, v in run.cases.items()}
    return {
        "revision": run.prediction_revision,
        "macro": s.score,
        "verdicts": s.verdict_score,
        "wrong_path": s.correct_verdict_wrong_path,
        "passed": s.probes.model_dump(),
        "false_support": s.false_support.model_dump(),
        "decisive": s.decisive_recall.model_dump(),
        "invalid": s.invalid,
        "missing": s.missing,
        "unassessed": s.unassessed.count,
        "exact_graphs": sum(
            _shape(predicted(submission[k])) == _shape(reference(root))
            for k, root in roots.items()
        ),
        "changed": sum(
            _shape(predicted(submission[k])) != _shape(predicted(baseline_proposal))
            for k, baseline_proposal in initial.items()
        ),
        "wins": sum(v > 0 for v in diffs.values()),
        "ties": sum(v == 0 for v in diffs.values()),
        "losses": sum(v < 0 for v in diffs.values()),
        "gain_pp": 100 * mean(diffs.values()),
        "topic_interval_pp": _paired_interval(
            diffs, {k: r.get("topic_id") or k for k, r in roots.items()}
        ),
        "teaching_cluster_interval_pp": _paired_interval(
            diffs, {k: r.get("topic_id") or "teaching" for k, r in roots.items()}
        ),
    }


def score(path, corpus, *, mode="held_out"):
    frozen = read(path)
    rows = frozen["rows"]
    models = proposals()
    ids = sorted(models["ensemble"])
    assert sorted(rows) == ids and len(ids) == 94
    for field in ("choice", "choice_without_direct"):
        models[field] = {k: models[rows[k][field]][k] for k in ids}

    # Only after choices have been loaded and validated, unblind the expert moves.
    roots = {k: ElementTree.parse(p).getroot() for k, p in corpus_paths(corpus, mode).items()}
    runs = {}
    for name, model in models.items():
        runs[name] = evaluate(roots, model, mode)
        print(name, runs[name].summary.score, flush=True)
    baseline = runs["ensemble"]
    assert len({r.suite_revision for r in runs.values()}) == 1
    assert baseline.summary.probes.total == 2708 and baseline.summary.probes.count == 1852
    assert not any(r.summary.invalid or r.summary.missing for r in runs.values())
    by_passage = {}
    best = {}
    for k in ids:
        support = {
            name: runs[name].cases[k].passed.count
            for name in ("ensemble", "draft", "independent")
        }
        best[k] = max(support, key=support.get)
        a = baseline.cases[k].passed
        b = runs["choice"].cases[k].passed
        assert b.count == support[rows[k]["choice"]]
        by_passage[k] = {
            "passes": support,
            "total": a.total,
            "delta": b.count - a.count,
            "delta_pp": 100 * (b.rate - a.rate),
            "status": rows[k]["status"],
        }
    models["oracle"] = {k: models[best[k]][k] for k in ids}
    runs["oracle"] = evaluate(roots, models["oracle"], mode)
    scores = {
        n: _summary(result, roots, models[n], baseline, models["ensemble"])
        for n, result in runs.items()
    }
    print("Best available whole-graph score", scores["oracle"]["macro"])
    headroom = Counter()
    for entry in by_passage.values():
        available = max(entry["passes"].values()) - entry["passes"]["ensemble"]
        headroom[entry["status"]] += 100 * available / entry["total"] / len(ids)
    return {
        "review_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "suite_revision": baseline.suite_revision,
        "summary": scores,
        "available_gain_pp_by_status": dict(headroom),
        "cases": by_passage,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", default=WORK, type=Path)
    parser.add_argument("--corpus", default=WORK / "arg-microtexts", type=Path)
    args = parser.parse_args()
    folder = args.work / "micro"
    save(folder / "scores.json", score(folder / "review.json", args.corpus))
