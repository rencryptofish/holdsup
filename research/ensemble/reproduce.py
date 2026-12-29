"""Reproduce stored submissions and measure fidelity v1. No model, no network."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from blind import digest
from folds import batches, by_topic
from policy import build

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fidelity-next"))

import extended
from compare import compare, outcomes
from fidelity_microtexts import corpus_paths, evaluate, segments
from microtexts import predicted, reference, signature
from prose import build as build_prose
from score import relation_stats
from transfer import corpus_slice, run

from holdsup import (
    audit_fidelity,
    extract_outline,
    extract_passage,
    extract_sentences,
    load_fidelity_suite,
    score_fidelity,
)
from holdsup.models import _parse_json

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
PRIOR = HERE.parent / "fidelity-next"


def load(path):
    return _parse_json(path.read_bytes())


def formatted(data):
    return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def require_same(observed, expected, message):
    if observed != expected:
        raise ValueError(message)


def roots_for(split, folder):
    if split == "old":
        return {
            k: ET.parse(path).getroot() for k, path in corpus_paths(folder, "held_out").items()
        }
    if split == "new":
        return corpus_slice(folder)
    if split == "extra":
        return {k: extended.align(g) for k, g in extended.subset(folder, "multiple").items()}
    raise ValueError("unknown relation set")


def verify_folds(split, folder, archive):
    """Recreate both training and test messages in memory and check original hashes."""

    manifest = load(HERE / "generation.json")["relation_batches"]
    graphs, groups = by_topic(folder, folder, split)
    sources = {}
    drafts = {}
    for s in sorted({s for s, k in groups}):
        sources[s] = {key: segments(root) for key, root in roots_for(s, folder).items()}
        drafts[s] = archive[s]["readings"]["a"]

    for fold, mapping, passages, training in batches(graphs, groups, sources, drafts):
        for prefix in ("cal", "direct"):
            name = f"{prefix}-{split}-{fold}"
            record = manifest[name]
            require_same(
                digest(formatted(mapping).encode()),
                record["mapping_sha256"],
                f"ticket assignment changed in {name}",
            )
            for item, text in (("training.txt", training), ("passages.txt", passages)):
                if prefix == "direct":
                    text = (
                        "\n".join(
                            line
                            for line in text.splitlines()
                            if not line.startswith("  Draft  ")
                        )
                        + "\n"
                    )
                require_same(
                    digest(text.encode()),
                    record["files_sha256"][item],
                    f"{item} changed in {name}",
                )


def measure(split, roots, submission):
    if split == "old":
        return evaluate(roots, submission, "held_out")
    if split == "new":
        return run(roots, submission)
    if split == "extra":
        return extended.evaluate(roots, "multiple", submission)
    raise ValueError("unknown relation set")


def graph_scores(roots, data, baseline):
    gold = {k: reference(root) for k, root in roots.items()}
    observed = {k: predicted(d) for k, d in data.items()}
    base = {k: predicted(d) for k, d in baseline.items()}
    stats = relation_stats(gold, base, observed)
    stats["exact"] = sum(
        gold[k][0] == observed[k][0] and signature(gold[k][1]) == signature(observed[k][1])
        for k in gold
    )
    return stats


def contrast(a, b, groups):
    result = compare(a, b, groups, 1789)
    for key in ("challenger", "incumbent", "split", "suite_revision"):
        del result[key]
    return result


def relations(split, folder, archive, prior):
    roots = roots_for(split, folder)
    sources = {k: segments(root) for k, root in roots.items()}
    groups = {k: g.get("topic_id") or k for k, g in roots.items()}
    require_same(
        digest(formatted(sources).encode()), archive["source_digest"], "wrong source export"
    )
    anchors = ["h", "i", "l"] if split == "old" else ["i", "l"]
    data = archive["readings"].copy()
    if split == "old":
        require_same(
            data["h"],
            load(BASE / "benchmarks/microtexts.held-out.json"),
            "original draft changed",
        )
    selected, usage = build(sources, data, anchors)
    require_same(selected, archive["selected"], "stored panel selections changed")
    require_same(usage, archive["usage"], "stored call counts changed")
    data.update(selected)
    if split == "old":
        require_same(
            data["h_stage2"],
            load(BASE / "benchmarks/microtexts.ensemble.json"),
            "different final submission",
        )
    if split == "new":
        data["local"] = prior["part2-descriptive"]["D"]
    if split == "extra":
        # Only predeclared comparisons on the reserved slice.
        data = {
            n: data[n]
            for n in ("a", "abc", "i", "i_stage1", "i_stage2", "l", "l_stage1", "l_stage2")
        }
    reports = {}
    rows = {}
    for name, batch in data.items():
        if batch.keys() != roots.keys():
            raise ValueError(f"incomplete submission in {name}")
        result = measure(split, roots, batch)
        reports[name] = result
        base = data[name[0]] if name.endswith(("_stage1", "_stage2")) else data["a"]
        rows[name] = {
            **outcomes(result),
            "relations": graph_scores(roots, batch, base),
            "decisive_correct": result.summary.decisive_recall.count,
            "passed": result.summary.probes.count,
        }
    comparisons = [("a", "abc")]
    for anchor in anchors:
        one, two = anchor + "_stage1", anchor + "_stage2"
        comparisons.extend([(anchor, one), (anchor, two), (one, two)])
    if split == "old":
        comparisons.extend([("h", "abc"), ("h", "i_stage2"), ("h", "l_stage2")])
    if split == "new":
        comparisons.extend([("local", "i_stage2"), ("a", "x"), ("a", "y")])
    if split == "extra":
        comparisons.extend([("a", "i_stage2"), ("abc", "i_stage2")])
    diffs = {f"{a}_to_{b}": contrast(reports[a], reports[b], groups) for a, b in comparisons}
    if split == "old":
        teaching = {k: g.get("topic_id") or "teaching" for k, g in roots.items()}
        diffs["h_to_h_stage2_teaching_cluster"] = contrast(
            reports["h"], reports["h_stage2"], teaching
        )
    return {
        "arguments": len(roots),
        "topics_or_documents": len(set(groups.values())),
        "probes": result.summary.probes.total,
        "decisive": result.summary.decisive_recall.total,
        "suite_revision": result.suite_revision,
        "readers": rows,
        "contrasts": diffs,
        "usage": usage,
    }


def compile_prose(method, src, answer, examples):
    stored = {"D": answer}
    if method == "sentence":
        return extract_sentences(src, responses=stored, target_first=True)
    if method in ("outline", "detailed"):
        return extract_outline(src, responses=stored, examples=method == "detailed")
    if method in ("passage", "worked"):
        return extract_passage(
            src, responses=stored, examples=examples if method == "worked" else None
        )
    raise ValueError("unknown passage reader")


def raw(name, archive, prior):
    existing = load_fidelity_suite()
    examples = [case.reference for case in existing.select("development").values()]
    if name == "existing":
        suite, split, base = existing, "held_out", "existing-targeted"
    elif name == "authored":
        suite, split, base = build_prose(), "development", "targeted"
    else:
        raise ValueError("unknown prose suite")
    src = suite.passages(split)
    data = {"local": prior[base]["D"]}
    for method, arm in archive.items():
        require_same(arm["responses"].keys(), src.keys(), "incomplete prose roster")
        raw_graphs = {}
        for key, text in src.items():
            response = compile_prose(method, text, arm["responses"][key], examples)
            graph = response.readings["D"]
            raw_graphs[key] = (
                graph.model_dump(mode="json", exclude={"source"}, exclude_none=True)
                if graph
                else None
            )
        submission = {"predictions": raw_graphs}
        require_same(
            digest(formatted(submission).encode()),
            arm["submission_digest"],
            "prose output changed",
        )
        data[method] = submission
    contrasts = [
        ("sentence", "detailed"),
        ("outline", "detailed"),
        ("passage", "worked"),
        ("local", "detailed"),
        ("local", "worked"),
        ("passage", "detailed"),
    ]
    return score_prose(suite, split, data, contrasts)


def score_prose(suite, split, data, contrasts):
    groups = {k: v.topic for k, v in suite.select(split).items()}
    reports = {}
    scores = {}
    for key, submission in data.items():
        if set(submission) != {"predictions"}:
            raise ValueError("only supply predictions to the scorer")
        result = score_fidelity(suite, submission, split=split)
        check = audit_fidelity(suite, submission, split=split)
        reports[key] = result
        scores[key] = {
            **outcomes(result),
            "claim_and_objection_coverage": check.mean_source_coverage,
            "passages_with_additions": check.passages_with_additions,
            "decisive_correct": result.summary.decisive_recall.count,
            "passed": result.summary.probes.count,
        }
    return {
        "arguments": len(groups),
        "probes": result.summary.probes.total,
        "decisive": result.summary.decisive_recall.total,
        "suite_revision": result.suite_revision,
        "readers": scores,
        "contrasts": {
            f"{a}_to_{b}": contrast(reports[a], reports[b], groups) for a, b in contrasts
        },
    }


def replay(first=None, second=None):
    path = HERE / "predictions.json"
    archive = load(path)
    prior = load(PRIOR / "reader-predictions.json")
    yield "archive_sha256", digest(path.read_bytes())
    for key in ("protocol.md", "decision.md"):
        yield key, digest((HERE / key).read_bytes())
    for key in ("authored", "existing"):
        yield key, raw(key, archive["prose"][key], prior)
    for key, path in [("old", first), ("new", second), ("extra", second)]:
        if path:
            if key != "extra":
                verify_folds(key, path, archive["relations"])
            yield key, relations(key, path, archive["relations"][key], prior)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--first", type=Path, help="pinned Part 1 corpus")
    p.add_argument("--second", type=Path, help="pinned Part 2 corpus")
    p.add_argument("--json", action="store_true", help="emit a full recomputed report")
    args = p.parse_args()
    expected = None if args.json else load(HERE / "results.json")
    values = {}
    for key, report in replay(args.first, args.second):
        if expected is not None:
            require_same(report, expected[key], f"archived result differs for {key}")
            if isinstance(report, dict):
                print(
                    f"{key} verified, {report['arguments']} arguments, {report['probes']} probes",
                    flush=True,
                )
        values[key] = report
    if args.json:
        print(formatted(values), end="")
    elif not (args.first and args.second):
        print(
            "Skipped external results without a corpus path. Supply --first and --second for all sets."
        )


if __name__ == "__main__":
    main()
