"""Compare two sealed arms, including costs and paired guardrail uncertainty."""

import argparse
import hashlib
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from statistics import quantiles
from xml.etree import ElementTree

from compare import DRAWS, compare
from score import (
    corpus_paths,
    corpus_slice,
    evaluate,
    predicted,
    read_seal,
    reference,
    relation_stats,
    run,
    sealed,
    stats_for_tasks,
)

from holdsup import FidelitySuite, audit_fidelity, score_fidelity

SEED = 1789
HIGHER = {"valid_arguments", "negative_coverage", "decisive_recall", "source_coverage"}


def measures(case, passage=None):
    trials = list(case.trials.values())
    negatives = sum(
        case.expected[k].verdict != "conditional"
        for row in trials
        for k in [row.before, row.after]
    )
    answered = sum(row.negative_endpoints for row in trials)
    false = sum(row.false_supports for row in trials)
    values = {
        "valid_arguments": (int(case.status == "scored"), 1),
        "decisive_recall": (
            sum(row.decisive and row.passed for row in trials),
            sum(row.decisive for row in trials),
        ),
        "negative_coverage": (answered, negatives),
        "conservative_false_support": (false + negatives - answered, negatives),
        "unassessed": (sum(row.unassessed for row in trials), len(trials)),
    }
    if passage is not None:
        values.update(
            {
                "source_coverage": (passage.coverage, 1),
                "flagged_additions": (int(bool(passage.additions)), 1),
            }
        )
    return values


def guardrails(a, b, groups, audits=(None, None), *, seed=SEED, draws=DRAWS):
    """Pool numerators within each resample with fixed genre weights.

    Numerators may differ across arms. All denominators here depend on the
    reference alone. Keep a count of draws in which a ratio was undefined.
    """
    by_group = defaultdict(list)
    rows = {}
    for key, case in sorted(a.cases.items()):
        by_group[(case.genre, groups[key])].append(key)
        first, second = (
            measures(r.cases[key], au.passages[key] if au else None)
            for r, au in zip((a, b), audits, strict=True)
        )
        if first.keys() != second.keys() or any(first[k][1] != second[k][1] for k in first):
            raise ValueError("reference denominators differ")
        rows[key] = {k: (first[k][0], second[k][0], first[k][1]) for k in first}
    metrics = list(next(iter(rows.values())))
    strata = defaultdict(list)
    for (genre, _), ids in by_group.items():
        sums = [
            (
                sum(rows[key][k][1] - rows[key][k][0] for key in ids),
                sum(rows[key][k][2] for key in ids),
            )
            for k in metrics
        ]
        strata[genre].append((len(ids), sums))
    sizes = {k: sum(size for size, _ in v) for k, v in strata.items()}
    rng = random.Random(seed)
    samples = [[] for _ in metrics]
    for _ in range(draws):
        numerators, denominators = [0.0] * len(metrics), [0.0] * len(metrics)
        for genre, pool in strata.items():
            picked = [rng.choice(pool) for _ in pool]
            factor = sizes[genre] / sum(n for n, _ in picked)
            for _, sums in picked:
                for i, (delta, n) in enumerate(sums):
                    numerators[i] += factor * delta
                    denominators[i] += factor * n
        for sample, delta, n in zip(samples, numerators, denominators, strict=True):
            if n:
                sample.append(100 * delta / n)
    out = {}
    for k, changes in zip(metrics, samples, strict=True):
        left, right, total = (math.fsum(r[k][i] for r in rows.values()) for i in range(3))
        interval = quantiles(changes, n=40, method="inclusive") if len(changes) > 1 else []
        out[k] = {
            "higher_is_better": k in HIGHER,
            "incumbent": left / total if total else None,
            "challenger": right / total if total else None,
            "difference_points": 100 * (right - left) / total if total else None,
            "paired_95_interval_points": [interval[0], interval[-1]] if interval else None,
            "defined_draws": len(changes),
            "preserved_point_estimate": (right >= left if k in HIGHER else right <= left)
            if total
            else None,
        }
    return out


def costs(left, right, gain):
    equivalents = gain["gain_points"] * gain["arguments"] / 100
    keys = ["calls", "input_tokens", "output_tokens", "seconds", "cost"]
    delta = {
        k: right[k] - left[k] if right[k] is not None and left[k] is not None else None
        for k in keys
    }
    return {
        "incumbent": left,
        "challenger": right,
        "net_argument_equivalents": equivalents,
        "incremental": delta,
        "incremental_per_equivalent": {
            k: x / equivalents if x is not None and equivalents > 0 else None
            for k, x in delta.items()
        },
    }


def contrast(corpus, split, runs, *, prose=False, threshold=5.0):
    if prose:
        suite = FidelitySuite.from_json(corpus.read_bytes())
        sources = {k: v.model_dump(exclude_none=True) for k, v in suite.passages(split).items()}
        groups = {k: case.topic for k, case in suite.select(split).items()}
    else:
        transfer = split == "transfer"
        roots = (
            corpus_slice(corpus)
            if transfer
            else {
                k: ElementTree.parse(p).getroot()
                for k, p in corpus_paths(corpus, split).items()
            }
        )
        groups = {k: g.attrib["topic_id"] if transfer else k for k, g in roots.items()}

    reports, audits, usage, records, guesses = [], [], [], [], []
    for directory, name in runs:
        manifest, batches, _ = (
            read_seal(directory, sources, prose=True)
            if prose
            else sealed(directory, roots, transfer=transfer)
        )
        if name not in batches:
            raise ValueError(f"missing arm {name}")
        answers = batches[name]
        if prose:
            data = {"predictions": answers}
            report = score_fidelity(suite, data, split=split)
            audit = audit_fidelity(suite, data, split=split)
        else:
            report = run(roots, answers) if transfer else evaluate(roots, answers, split)
            guesses.append({k: predicted(v) if v else None for k, v in answers.items()})
            audit = None
        audits.append(audit)
        reports.append(report)
        usage.append(stats_for_tasks(manifest["usage"], name))
        records.append(
            {
                "arm": name,
                "submission_sha256": manifest["submissions"][name],
                "manifest_sha256": hashlib.sha256(
                    (directory / "sealed.json").read_bytes()
                ).hexdigest(),
            }
        )
    result = compare(*reports, groups, SEED)
    result["runs"] = records
    result["budget"] = costs(*usage, result)
    result["guardrails"] = guardrails(*reports, groups, audits)
    if not prose:
        result["links"] = relation_stats({k: reference(g) for k, g in roots.items()}, *guesses)
    result["decision"] = {
        "worthwhile_points": threshold,
        "interval_above_zero": result["paired_95_interval_points"][0] > 0,
        "clears_threshold": result["gain_points"] >= threshold,
        "worsened": [
            k for k, v in result["guardrails"].items() if v["preserved_point_estimate"] is False
        ],
        "unmeasured": [
            k for k, v in result["guardrails"].items() if v["preserved_point_estimate"] is None
        ],
        "scope": "Development and public transfer tests are exploratory. Adoption requires fresh, independently reviewed passages.",
    }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument(
        "--split", required=True, choices=["development", "held_out", "transfer"]
    )
    parser.add_argument("--passages", action="store_true")
    parser.add_argument("--base", nargs=2, required=True, metavar=("DIR", "ARM"))
    parser.add_argument("--trial", nargs=2, required=True, metavar=("DIR", "ARM"))
    parser.add_argument("--threshold", type=float, default=5)
    args = parser.parse_args()
    try:
        pairs = [(Path(d), k) for d, k in (args.base, args.trial)]
        result = contrast(
            args.corpus, args.split, pairs, prose=args.passages, threshold=args.threshold
        )
        print(json.dumps(result, indent=2, sort_keys=True))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
