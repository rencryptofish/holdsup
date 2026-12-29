"""Evaluate a previously sealed relation pilot. Never imported by generation."""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path
from statistics import mean
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "benchmarks"))
from compare import compare, outcomes
from fidelity_microtexts import corpus_paths, evaluate, segments
from microtexts import predicted, reference, signature
from transfer import corpus_slice, run

from holdsup import FidelitySuite, audit_fidelity, score_fidelity
from holdsup.models import _parse_json
from holdsup.passage_reader import PassageResult
from holdsup.reader import RelationResult


def sealed(directory, roots, *, transfer):
    exported = {k: segments(root) for k, root in roots.items()}
    return read_seal(directory, exported, sort=transfer)


def read_seal(directory, exported, *, sort=False, prose=False):
    manifest = _parse_json((directory / "sealed.json").read_bytes())
    if _parse_json((directory / "config.json").read_bytes()) != manifest["config"]:
        raise ValueError("different reader configuration")
    payload = (
        json.dumps(exported, indent=2, ensure_ascii=False, sort_keys=sort) + "\n"
    ).encode()
    if hashlib.sha256(payload).hexdigest() != manifest["config"]["input_sha256"]:
        raise ValueError("this run used a different source export")
    if manifest["passages"] != len(exported) or len(manifest["logs"]) != len(exported):
        raise ValueError("incomplete run manifest")
    submissions = {}
    for key, expected in manifest["submissions"].items():
        if not re.fullmatch("[A-Za-z0-9_]+", key):
            raise ValueError("invalid arm name")
        raw = (directory / f"{key}.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("a sealed submission changed")
        batch = _parse_json(raw)
        if prose:
            if not isinstance(batch, dict) or batch.keys() != {"predictions"}:
                raise ValueError("model may submit predictions only")
            batch = batch["predictions"]
        if not isinstance(batch, dict) or batch.keys() != exported.keys():
            raise ValueError("sealed submissions must preserve every ID including omissions")
        submissions[key] = batch
    sessions = {}
    for name, expected in manifest["logs"].items():
        if not re.fullmatch(r"[0-9]+\.json", name):
            raise ValueError("invalid log name")
        raw = (directory / "history" / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("a sealed response log changed")
        log = _parse_json(raw)
        key = log["id"]
        record = (PassageResult if prose else RelationResult).model_validate(log["result"])
        readings = record.readings
        if prose:
            readings = {
                k: (
                    arg.model_dump(mode="json", exclude={"source"}, exclude_none=True)
                    if arg
                    else None
                )
                for k, arg in record.readings.items()
            }
        if (
            key not in exported
            or key in sessions
            or record.pending
            or readings != {k: v[key] for k, v in submissions.items()}
        ):
            raise ValueError("the response log does not match the sealed submission")
        sessions[key] = record
    return manifest, submissions, sessions


def score_prose(directory, suite, split):
    sources = {k: v.model_dump(exclude_none=True) for k, v in suite.passages(split).items()}
    manifest, batches, _ = read_seal(directory, sources, prose=True)
    if "D" not in batches:
        raise ValueError("a direct control is required")
    packages = {k: {"predictions": v} for k, v in batches.items()}
    reports = {k: score_fidelity(suite, data, split=split) for k, data in packages.items()}
    base = reports["D"]
    groups = {k: case.topic for k, case in suite.select(split).items()}
    stats = {}
    for name, report in reports.items():
        audit = audit_fidelity(suite, packages[name], split=split)
        stats[name] = {
            **outcomes(report),
            "by_genre": report.summary.by_genre,
            "by_kind": {k: v.model_dump() for k, v in report.summary.by_kind.items()},
            "normalized_scheme_fidelity": audit.normalized_scheme_fidelity,
            "mean_source_coverage": audit.mean_source_coverage,
            "passages_with_additions": audit.passages_with_additions,
            "passages_needing_review": audit.passages_needing_review,
            "usage": stats_for_tasks(manifest["usage"], name),
            "vs_direct": paired(base, report, groups),
        }
    return {
        "protocol": base.protocol,
        "suite_revision": base.suite_revision,
        "suite": base.suite,
        "split": split,
        "arguments": len(sources),
        "topics": len(set(groups.values())),
        "probes": base.summary.probes.total,
        "bootstrap_draws": 10000,
        "seed": 1789,
        "config": manifest["config"],
        "submissions": manifest["submissions"],
        "usage": manifest["usage"],
        "arms": stats,
        "contrasts": {
            f"{k}_vs_B": paired(reports["B"], reports[k], groups)
            for k in ("T", "G")
            if k in reports and "B" in reports
        },
        "sealed_sha256": hashlib.sha256((directory / "sealed.json").read_bytes()).hexdigest(),
    }


def links(batch):
    return {
        (k, s, r, t) for k, v in batch.items() if v is not None for s, r, t in signature(v[1])
    }


def relation_stats(gold, baseline, predictions):
    expected, original, guessed = links(gold), links(baseline), links(predictions)
    correct = guessed & expected
    before = original & expected
    out = {}
    for label, pred in [
        ("supports", lambda m: m[2] == ">"),
        ("attacks", lambda m: m[2] != ">"),
        ("undercuts", lambda m: m[2] == "~"),
        ("linked", lambda m: len(m[1]) > 1),
    ]:
        total = sum(map(pred, expected))
        proposed = sum(map(pred, guessed))
        matched = sum(map(pred, correct))
        out[label] = {
            "expected": total,
            "predicted": proposed,
            "matched": matched,
            "f1": 2 * matched / (total + proposed) if total + proposed else None,
            "broken": sum(map(pred, before - correct)),
            "restored": sum(map(pred, correct - before)),
        }
    out["correct_theses"] = sum(
        v is not None and v[0] == gold[k][0] for k, v in predictions.items()
    )
    return out


def stats_for_tasks(usage, arm):
    keys = ["D"]
    if arm.startswith(("S_", "Q_")) or arm == "U":
        keys.extend(["I1", "I2"])
    if arm != "D" and not arm.startswith("S_"):
        keys.append("J" if arm == "greedy" else arm)
    counts = Counter()
    for key in keys:
        counts.update(usage.get(key, {}))
    return {
        **{key: counts[key] for key in ("calls", "errors", "seconds")},
        **{
            key: counts[key] if counts[key + "_reported"] == counts["calls"] else None
            for key in ("input_tokens", "output_tokens", "cost")
        },
    }


def paired(a, b, groups):
    result = compare(a, b, groups, 1789)
    diffs = [
        Fraction(b.cases[k].passed.count - c.passed.count, c.passed.total)
        for k, c in a.cases.items()
    ]
    pairs = {
        key: result[key]
        for key in ["gain_points", "wins", "ties", "losses", "paired_95_interval_points"]
    }
    pairs["gain_excluding_biggest_win_points"] = (
        float(100 * (sum(diffs) - max(diffs)) / (len(diffs) - 1)) if len(diffs) > 1 else None
    )
    return pairs


def ceiling(roots, sessions, reports):
    """Answer-key access only after freezing all answers, on development only."""
    scores = {"three_independent": [], "joint_pool": [], "selected_arms": []}
    decoded = truncated = admissible = 0
    for key, root in roots.items():
        session = sessions[key]
        cache = {
            session.readings[k]: Fraction(r.cases[key].passed.count, r.cases[key].passed.total)
            for k, r in reports.items()
        }

        def score(code, key=key, root=root, cache=cache):
            if code not in cache:
                item = evaluate({key: root}, {key: code}, "development").cases[key].passed
                cache[code] = Fraction(item.count, item.total)
            return cache[code]

        d = session.readings["D"]
        scores["selected_arms"].append(max(cache.values()))
        draws = [d]
        for call in session.calls:
            if call.task in ("I1", "I2") and not call.error and call.completion:
                draws.append(call.reading or _parse_json(call.completion.text)["reading"])
        scores["three_independent"].append(max(map(score, draws)))
        pool = [d]
        if session.decoding:
            decoded += 1
            truncated += int(session.decoding.truncated)
            admissible += session.decoding.admissible
            pool.extend(session.decoding.candidates)
        scores["joint_pool"].append(max(map(score, pool)))
    return {
        "uses_answer_key": True,
        "decoded": decoded,
        "truncated": truncated,
        "admissible": admissible,
        **{k: float(mean(v)) for k, v in scores.items()},
    }


def score_run(directory, corpus, split):
    transfer = split == "transfer"
    roots = (
        corpus_slice(corpus)
        if transfer
        else {k: ElementTree.parse(p).getroot() for k, p in corpus_paths(corpus, split).items()}
    )
    groups = {k: g.attrib["topic_id"] for k, g in roots.items()} if transfer else None
    manifest, batches, sessions = sealed(directory, roots, transfer=transfer)
    if "D" not in batches:
        raise ValueError("a direct control is required")
    gold = {k: reference(g) for k, g in roots.items()}
    reports = {}
    stats = {}
    answers = {}
    for name, batch in batches.items():
        reports[name] = run(roots, batch) if transfer else evaluate(roots, batch, split)
        answers[name] = {k: predicted(code) if code else None for k, code in batch.items()}
    for name, report in reports.items():
        stats[name] = {
            **outcomes(report),
            "relations": relation_stats(gold, answers["D"], answers[name]),
            "usage": stats_for_tasks(manifest["usage"], name),
            "vs_direct": paired(reports["D"], report, groups),
        }
    contrasts = {}
    for challenger, controls in [
        ("T", ["B", "F"]),
        ("G", ["B"]),
        ("J", ["greedy", "B"]),
        (
            "Q_combined",
            [
                "S_" + manifest["config"]["options"]["selector"],
                "Q_disagreement",
                "Q_random",
                "Q_impact",
                "U",
            ],
        ),
    ]:
        for control in controls:
            if {challenger, control} <= reports.keys():
                contrasts[f"{challenger}_vs_{control}"] = paired(
                    reports[control], reports[challenger], groups
                )
    result = {
        "protocol": reports["D"].protocol,
        "suite_revision": reports["D"].suite_revision,
        "suite": reports["D"].suite,
        "split": split,
        "arguments": len(roots),
        "topics": len(set(groups.values())) if groups else None,
        "probes": reports["D"].summary.probes.total,
        "bootstrap_draws": 10000,
        "seed": 1789,
        "config": manifest["config"],
        "submissions": manifest["submissions"],
        "usage": manifest["usage"],
        "arms": stats,
        "contrasts": contrasts,
        "sealed_sha256": hashlib.sha256((directory / "sealed.json").read_bytes()).hexdigest(),
    }
    if split == "development" and manifest["config"]["options"]["keep_candidates"]:
        result["diagnostic_ceiling"] = ceiling(roots, sessions, reports)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("corpus", type=Path)
    parser.add_argument(
        "--passages",
        action="store_true",
        help="score a passage suite file instead of a corpus directory",
    )
    parser.add_argument(
        "--split", required=True, choices=["development", "held_out", "transfer"]
    )
    args = parser.parse_args()
    try:
        results = (
            score_prose(args.run, FidelitySuite.from_json(args.corpus.read_bytes()), args.split)
            if args.passages
            else score_run(args.run, args.corpus, args.split)
        )
        print(json.dumps(results, indent=2, sort_keys=True))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
