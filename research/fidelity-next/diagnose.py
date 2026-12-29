"""Retrospective error analysis for the frozen v1 relation benchmark.

The parser never gets a label here. The simulator scores every legal local
edit with the unchanged v1 grader, then uses the reference to choose the best
per document. That last step is an oracle, not a deployable selector.

Only aggregate counts leave the process. Supply a permitted, pinned checkout
of Peldszus & Stede's Arg-Microtexts corpus (CC BY-NC-SA 4.0).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations, product
from math import ceil, comb
from pathlib import Path
from statistics import mean, median
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks"))
from fidelity_microtexts import (  # noqa: E402
    DEV,
    HELD,
    XML_SHA256,
    corpus_paths,
    evaluate,
    segments,
)
from microtexts import as_argument, predicted, reference, signature, unit_symbols  # noqa: E402


def encode(thesis, moves):
    return " ".join(
        [thesis, *["+".join(src) + kind + dest for src, (kind, dest) in sorted(moves.items())]]
    )


def discrepancy(gold, given):
    """Partition arguments. A grouping mismatch may also entail other misses."""
    root, moves = gold
    thesis, answer = given
    if root != thesis:
        return "thesis"
    if moves.keys() != answer.keys():
        return "different_groups"
    # Within a matched partition, ~ points to the move from an entire group.
    # For cross-type comparisons use membership in that group for attachment.
    owner = {i: group for group in moves for i in group}
    differences = set()
    for source, (kind, dest) in moves.items():
        role, parent = answer[source]
        left = set(owner[dest]) if kind == "~" else {dest}
        right = set(owner[parent]) if role == "~" else {parent}
        if kind != role:
            differences.add("kind")
        if left.isdisjoint(right):
            differences.add("target")
    return "_and_".join(sorted(differences)) or "exact"


def proposed_moves(units, moves):
    """Only the submitted links and the unit roster, no reference information."""
    for group, (kind, dest) in moves.items():
        for role, target in product(">!~", units):
            if (role, target) == (kind, dest) or target in group:
                continue
            category = (
                "type_only"
                if target == dest
                else "target_only"
                if role == kind
                else "type_and_target"
            )
            subtype = (
                "attack_to_attack"
                if kind != ">" and role != ">"
                else "support_to_support"
                if kind == role == ">"
                else "switch_polarity"
            )
            yield category, subtype, {**moves, group: (role, target)}
        # Split a group into two parts that inherit its original outgoing move.
        for size in range(1, len(group)):
            for first in combinations(group, size):
                if group[0] not in first:
                    continue
                second = tuple(k for k in group if k not in first)
                split = moves.copy()
                del split[group]
                split[first] = split[second] = (kind, dest)
                yield "regroup", "split", split
    # Join two groups. Where they differ in role or target, inherit one of
    # the two links, and account for this compound operation separately.
    for a, b in combinations(moves, 2):
        for outgoing in sorted({moves[a], moves[b]}):
            joined = moves.copy()
            del joined[a], joined[b]
            joined[tuple(sorted(a + b))] = outgoing
            kind = "regroup" if moves[a] == moves[b] else "join_and_redirect"
            yield kind, "join", joined


def candidates(units, thesis, moves):
    """One proposal per distinct graph, tagging its possible edit families."""
    base = signature(moves)
    results = {}
    for family, subtype, trial in proposed_moves(units, moves):
        try:
            as_argument(units, thesis, trial)
        except ValueError:
            continue  # for example a cycle, or an undercut of the thesis
        key = frozenset(signature(trial))
        if key == base:
            continue
        _, groups = results.setdefault(key, (encode(thesis, trial), set()))
        groups.update((family, subtype, "any"))
        if family in {"type_only", "target_only", "type_and_target"}:
            groups.add("one_link")
        else:
            groups.add("one_group_change")
    return list(results.values())


def summary(scores):
    return {
        "arguments": len(scores),
        "macro_score": float(mean(scores)),
        "perfect": scores.count(1),
        "zero": scores.count(0),
    }


def random_shortlist_gain(base, choices, size):
    """Expected gain if an oracle picks from a uniform subset and the original.

    Sampling is without replacement. Each subset has a unique highest index
    in the sorted list, even when several choices have the same score.
    """
    k = min(len(choices), size)
    if k < 1:
        return Fraction(0)
    return sum(
        (score - base) * comb(rank, k - 1)
        for rank, score in enumerate(sorted(choices))
        if score > base and rank >= k - 1
    ) / Fraction(comb(len(choices), k))


def false_acceptances(case):
    """State IDs with a false acceptance, using the scorer's verdict policy."""
    return {
        key
        for key, ref in case.expected.items()
        if ref.verdict != "conditional"
        and case.observed[key].verdict in {"supported", "conditional"}
    }


def headroom(items):
    """Measure the best eligible change per argument, always allowing no edit."""
    base = [a for a, _ in items]
    pick = [max([a, *choices]) for a, choices in items]
    diff = [b - a for a, b in zip(base, pick, strict=True)]
    random_edit = [mean(choices) if choices else a for a, choices in items]
    alternatives = [v - a for a, choices in items for v in choices]
    return {
        "distinct_alternatives": len(alternatives),
        "improving_edits": sum(v > 0 for v in alternatives),
        "harmful_edits": sum(v < 0 for v in alternatives),
        "eligible_arguments": sum(bool(choices) for _, choices in items),
        "improvable_arguments": sum(d > 0 for d in diff),
        "newly_perfect_arguments": pick.count(1) - base.count(1),
        "best_macro_score": float(mean(pick)),
        "best_gain_points": float(100 * mean(diff)),
        "uniform_edit_macro_score": float(mean(random_edit)),
        "median_candidates_per_argument": median([len(c) for _, c in items]),
        "uniform_shortlist_oracle_gain_points": {
            str(k): float(100 * mean(random_shortlist_gain(a, c, k) for a, c in items))
            for k in (1, 3, 5, 10)
        },
        "review_budget": {
            str(k): {
                "best_gain_points": float(
                    100 * sum(sorted(diff, reverse=True)[:k]) / len(diff)
                ),
                "random_targets_oracle_choice_points": float(100 * k * mean(diff) / len(diff)),
            }
            for k in sorted({ceil(len(diff) / 10), ceil(len(diff) / 4)})
        },
    }


def diagnostic(corpus, split):
    paths = corpus_paths(corpus, split)
    roots = {key: ElementTree.parse(path).getroot() for key, path in paths.items()}
    raw = (HELD if split == "held_out" else DEV).read_bytes()
    given = json.loads(raw)
    if set(given) != set(paths):
        raise ValueError("a prediction is required for each selected argument")
    baseline = evaluate(roots, given, split)
    control = evaluate(roots, {}, split, "reference")
    if control.summary.score != 1.0 or baseline.summary.invalid:
        raise ValueError("unexpected invalid graph or disagreement in reference replay")
    if split == "held_out":
        saved = json.loads((ROOT / "benchmarks/fidelity_microtexts.results.json").read_bytes())
        if (
            baseline.summary.model_dump() != saved["summary"]
            or hashlib.sha256(raw).hexdigest() != saved["submission_sha256"]
            or baseline.suite_revision != saved["suite_revision"]
        ):
            raise ValueError("frozen baseline did not reproduce")
    slices = defaultdict(list)
    by_status = defaultdict(list)
    cases = []
    histogram = Counter()
    perfect_edits = exact_edits = 0
    # A proposal from one graph cannot change another graph's labels or tests.
    for name, root in roots.items():
        key = reference(root)
        reading = predicted(given[name])
        original = baseline.cases[name]
        old_false = false_acceptances(original)
        n = original.passed.total
        value = Fraction(original.passed.count, n)
        bucket = discrepancy(key, reading)
        if (bucket == "exact") != (
            key[0] == reading[0] and signature(key[1]) == signature(reading[1])
        ):
            raise AssertionError("inconsistent exact-match classification")
        slices[bucket].append(value)
        roles = {k for k, _ in key[1].values()}
        by_status["has_undercut" if "~" in roles else "no_undercut"].append(value)
        by_status[
            "has_linked_input" if any(len(g) > 1 for g in key[1]) else "no_linked_input"
        ].append(value)
        choices = defaultdict(list)
        units = unit_symbols(segments(root), name)
        for variant, tags in candidates(units, *reading):
            score = evaluate({name: root}, {name: variant}, split).cases[name]
            if (
                score.status != "scored"
                or score.expected != original.expected
                or score.passed.total != n
            ):
                raise AssertionError("an edit changed the test or failed validation")
            outcome = Fraction(score.passed.count, n)
            if value < 1 and outcome == 1:
                perfect_edits += 1
                exact_edits += discrepancy(key, predicted(variant)) == "exact"
            for tag in tags:
                choices[tag].append(outcome)
            # A stricter descriptive ceiling also forbids new false supports
            # and losing credit on any previously correct intervention.
            if false_acceptances(score) <= old_false and all(
                not old.passed or score.trials[k].passed for k, old in original.trials.items()
            ):
                choices["any_without_regressions"].append(outcome)
        histogram[sum(v > value for v in choices["any"])] += 1
        cases.append((value, choices))
    families = sorted({key for _, choices in cases for key in choices})
    return {
        "scope": "Retrospective oracle. No learned predictions or release claims.",
        "split": split,
        "protocol": baseline.protocol,
        "xml_sha256": XML_SHA256,
        "submission_sha256": hashlib.sha256(raw).hexdigest(),
        "suite_revision": baseline.suite_revision,
        "baseline": baseline.summary.model_dump(),
        "reference_replay": control.summary.score,
        "disjoint_slices": {
            k: {
                **summary(v),
                "share_of_score_gap_points": float(100 * sum(1 - x for x in v) / len(cases)),
            }
            for k, v in slices.items()
        },
        "overlapping_slices": {k: summary(v) for k, v in by_status.items()},
        "improving_edits_per_argument": {str(n): k for n, k in histogram.items()},
        "edits_from_imperfect_to_perfect": perfect_edits,
        "of_those_matching_reference_graph": exact_edits,
        "oracle": {
            family: headroom([(value, choices[family]) for value, choices in cases])
            for family in families
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--split", choices=["development", "held_out"], default="development")
    args = parser.parse_args()
    print(json.dumps(diagnostic(args.corpus, args.split), indent=2, sort_keys=True))
