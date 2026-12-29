"""Compare two sealed v1 --details reports, retaining missing predictions."""

import argparse
import json
import random
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import mean, quantiles

from holdsup import FidelityResult
from holdsup.fidelity import _aggregate
from holdsup.fidelity_audit import negative_counts
from holdsup.models import _parse_json

DRAWS = 10_000


def read(path):
    raw = _parse_json(path.read_bytes())
    if not isinstance(raw, dict) or "cases" not in raw:
        raise ValueError(f"{path} needs a --details report")
    report = FidelityResult.model_validate(
        {k: v for k, v in raw.items() if k in FidelityResult.model_fields}
    )
    if report.run != "submission" or not report.cases:
        raise ValueError(
            "compare actual submissions, excluding reference and unchanged controls"
        )
    if report.summary != _aggregate(report.cases, report.scope):
        raise ValueError("report summary does not match its cases")
    return report, raw.get("clusters")


def outcomes(report):
    s = report.summary
    negatives, answered, false = negative_counts(report)
    return {
        "prediction_revision": report.prediction_revision,
        "macro_fidelity": s.score,
        "verdict_agreement": s.verdict_score,
        "correct_verdict_wrong_path": s.correct_verdict_wrong_path,
        "decisive_recall": s.decisive_recall.rate,
        "valid_arguments": s.arguments - len(s.missing) - len(s.invalid),
        "unassessed": s.unassessed.rate,
        "negative_endpoints": negatives,
        "answered_negatives": answered,
        "false_acceptances": false,
        "false_support": s.false_support.rate,
        "conservative_false_support": (
            (false + negatives - answered) / negatives if negatives else None
        ),
    }


def bootstrap(strata, seed):
    """Resample whole clusters within each genre. Preserve genre weights."""
    rng = random.Random(seed)
    weights = [sum(count for _, count in group) for group in strata]
    n = sum(weights)
    samples = []
    for _ in range(DRAWS):
        value = 0.0
        for groups, weight in zip(strata, weights, strict=True):
            total, size = 0.0, 0
            for _ in groups:
                delta, count = rng.choice(groups)
                total += delta
                size += count
            value += weight * total / size
        samples.append(100 * value / n)
    cuts = quantiles(samples, n=40, method="inclusive")
    return [cuts[0], cuts[-1]]


def compare(base, trial, groups, seed):
    for key in ("protocol", "scope", "suite", "suite_revision", "split"):
        if getattr(base, key) != getattr(trial, key):
            raise ValueError(f"different {key}")
    if base.cases.keys() != trial.cases.keys():
        raise ValueError("different arguments")
    if groups is None:
        groups = {k: k for k in base.cases}
    if not isinstance(groups, dict) or groups.keys() != base.cases.keys():
        raise ValueError("a cluster is required for each argument")
    genres = {}
    changes = {}
    for k in sorted(base.cases):
        a, b = base.cases[k], trial.cases[k]
        if a.genre != b.genre or a.expected != b.expected or a.trials.keys() != b.trials.keys():
            raise ValueError(f"different reference or tests for {k}")
        for name, left in a.trials.items():
            right = b.trials[name]
            if (left.before, left.after) != (right.before, right.after):
                raise ValueError("different interventions")
        cluster = groups[k]
        if (
            not isinstance(cluster, str)
            or not cluster
            or genres.setdefault(cluster, a.genre) != a.genre
        ):
            raise ValueError("use nonempty cluster IDs nested within genre")
        changes[k] = Fraction(b.passed.count - a.passed.count, len(a.trials))
    totals = defaultdict(list)
    for k, delta in changes.items():
        totals[groups[k]].append(delta)
    strata = defaultdict(list)
    for cluster, values in totals.items():
        strata[genres[cluster]].append((float(sum(values)), len(values)))
    return {
        "suite_revision": base.suite_revision,
        "split": base.split,
        "arguments": len(changes),
        "clusters_by_genre": {k: len(v) for k, v in strata.items()},
        "incumbent": outcomes(base),
        "challenger": outcomes(trial),
        "gain_points": float(100 * mean(changes.values())),
        "wins": sum(v > 0 for v in changes.values()),
        "ties": sum(v == 0 for v in changes.values()),
        "losses": sum(v < 0 for v in changes.values()),
        "bootstrap_seed": seed,
        "bootstrap_draws": DRAWS,
        "paired_95_interval_points": bootstrap(list(strata.values()), seed),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("incumbent", type=Path)
    parser.add_argument("challenger", type=Path)
    parser.add_argument(
        "--clusters", type=Path, help="optional JSON map from argument ID to source group"
    )
    parser.add_argument("--seed", type=int, default=1789)
    args = parser.parse_args()
    try:
        first, g1 = read(args.incumbent)
        second, g2 = read(args.challenger)
        if g1 != g2 or (g1 is not None and args.clusters):
            raise ValueError("use identical embedded clusters without overrides")
        mapping = _parse_json(args.clusters.read_bytes()) if args.clusters else g1
        if args.clusters and not isinstance(mapping, dict):
            raise ValueError("supply a cluster mapping")
        print(json.dumps(compare(first, second, mapping, args.seed), indent=2))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
