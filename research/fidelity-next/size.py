"""Pilot planning with paired document differences and whole source clusters.

An empirical planning approximation, not a significance test or an adoption rule.
"""

import argparse
import json
import math
import random
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import mean, quantiles, stdev

from compare import compare, read


def plan(first, second, groups, *, effect=5, counts=(20, 50, 100), draws=5000, seed=1789):
    if not 0 < effect <= 100 or draws < 100 or not counts or min(counts) < 1:
        raise ValueError("positive counts, a 0..100 point gain and at least 100 draws required")
    paired = compare(first, second, groups, seed)
    pools = defaultdict(lambda: defaultdict(list))
    deltas = []
    for key, a in sorted(first.cases.items()):
        b = second.cases[key]
        delta = float(Fraction(b.passed.count - a.passed.count, a.passed.total))
        deltas.append(delta)
        pools[a.genre][groups[key] if groups else key].append(delta)
    if any(len(g) < 2 for g in pools.values()):
        raise ValueError("need two or more independent clusters per genre for planning")
    sd = stdev(deltas)
    if not sd:
        raise ValueError("pilot has no variation to estimate precision")
    rng = random.Random(seed)
    target = effect / 100
    strata = []
    for g in pools.values():
        clusters = [(sum(xs), len(xs)) for xs in g.values()]
        observed = sum(s for s, _ in clusters) / sum(n for _, n in clusters)
        strata.append((clusters, observed))
    rows = []
    for count in counts:
        noise = []
        sizes = []
        for _ in range(draws):
            n = 0
            estimate = 0
            for clusters, observed in strata:
                weight, total = 0, 0.0
                for _ in range(count):
                    value, size = rng.choice(clusters)
                    total += value
                    weight += size
                estimate += total / weight - observed
                n += weight
            noise.append(estimate / len(strata))
            sizes.append(n)
        # Shift the centered sampling errors to a specified true effect.
        # Estimate rejection using the upper 2.5% tail under zero gain.
        center = mean(noise)
        errors = [v - center for v in noise]
        cutoff = quantiles(errors, n=40, method="inclusive")[-1]
        rows.append(
            {
                "groups_per_genre": count,
                "mean_documents": mean(sizes),
                "estimated_detection_probability": mean(target + e > cutoff for e in errors),
                "detection_and_worthwhile_gain": mean(
                    target + e > cutoff and target + e >= target for e in errors
                ),
            }
        )
    return {
        "pilot": paired["clusters_by_genre"],
        "sd_document_differences": sd,
        "assumed_true_gain_points": effect,
        "independent_pairs_normal_approximation": math.ceil((2.802 * sd / target) ** 2),
        "equal_genre_weights": True,
        "simulations": rows,
        "draws": draws,
        "seed": seed,
        "scope": "Centered empirical errors at fixed pilot variance. Excludes safety outcomes and annotation uncertainty. Re-estimate on representative pilot sources.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("incumbent", type=Path)
    parser.add_argument("challenger", type=Path)
    parser.add_argument("--clusters", type=Path)
    parser.add_argument("--effect", type=float, default=5)
    parser.add_argument("--counts", nargs="+", type=int, default=[20, 50, 100])
    parser.add_argument("--draws", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=1789)
    args = parser.parse_args()
    try:
        a, ga = read(args.incumbent)
        b, gb = read(args.challenger)
        if ga != gb or (ga is not None and args.clusters):
            raise ValueError("use identical clusters without overrides")
        groups = json.loads(args.clusters.read_bytes()) if args.clusters else ga
        print(
            json.dumps(
                plan(
                    a,
                    b,
                    groups,
                    effect=args.effect,
                    counts=args.counts,
                    draws=args.draws,
                    seed=args.seed,
                ),
                indent=2,
            )
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
