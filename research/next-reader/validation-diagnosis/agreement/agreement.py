"""Replay the archived M readings and audit agreement without changing any scores."""

from __future__ import annotations

import argparse
import json
import sys
from itertools import combinations, permutations
from pathlib import Path
from statistics import mean

from holdsup import score_fidelity
from holdsup.grounding import check_grounding

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from last_comparison import SIZES, runs  # noqa: E402
from reader_study import BASE, dump, read  # noqa: E402

ARMS = {"roles": "baseline", "grounded": "candidate"}
GROUPS = SIZES | {"separate": 21, "joint": 21}


def structure(arg):
    """Canonicalize by source occurrences, allowing anonymous reconstructed nodes.

    We assert the properties of these archives that make step shapes unique and
    exhaustive relabeling of implicit nodes cheap. No alignment by raw node IDs.
    """
    grounding = check_grounding(arg)
    stated = {k: (g.start, g.end) for k, g in grounding.items() if g.location == "unique"}
    implicit = [k for k, g in grounding.items() if g.location == "reconstructed"]
    assert len(set(stated.values())) == len(stated)
    assert len(stated) + len(implicit) == len(arg.claims) and len(implicit) <= 3

    def encode(order):
        names = stated | {k: (-1, i) for i, k in enumerate(order)}
        steps = {
            k: (
                names[s.conclusion],
                tuple(sorted(names[i] for i in s.premises)),
                tuple(sorted(names[i] for i in s.backing)),
                s.force,
                s.scheme,
            )
            for k, s in arg.steps.items()
        }
        assert len(set(steps.values())) == len(steps)
        attacks = [
            (
                names[o.by],
                o.kind,
                steps[o.target] if o.kind == "undercut" else names[o.target],
                steps[o.via] if o.via else (),
            )
            for o in arg.objections.values()
        ]
        return (
            tuple(sorted(steps.values())),
            names[arg.thesis],
            tuple(sorted(names.values())),
            tuple(sorted(attacks)),
        )

    return min(map(encode, permutations(implicit)))


def labels(values):
    """Encode a within-passage partition. The first entry is always the reference."""
    lookup = {}
    return [lookup.setdefault(x, len(lookup)) for x in values][1:]


def replay():
    frozen = read(BASE / "final-results.json")
    groups = {k: {} for k in SIZES}
    assert frozen["profile"] == "grounded"
    for arm, side in ARMS.items():
        for group, suite, n, graphs, revision in runs(arm):
            scored = score_fidelity(suite, {"predictions": graphs})
            old = frozen[side][group]["runs"][n - 1]
            assert scored.prediction_revision == old["revision"]
            assert not revision or revision == old["revision"]
            for k, c in scored.cases.items():
                assert c.status == "scored"
                if k not in groups[group]:
                    groups[group][k] = {
                        "shapes": [structure(suite.cases[k].reference)],
                        "probes": list(c.trials),
                        "passed": [],
                        "paths": [],
                        "v1_structure": [],
                    }
                row = groups[group][k]
                assert list(c.trials) == row["probes"]
                assert len(row["shapes"]) == n + 3 * list(ARMS).index(arm)
                row["shapes"].append(structure(graphs[k]))
                row["v1_structure"].append(c.reading.structure_exact)
                for metric in ("passed", "paths"):
                    bits = "".join(
                        "1" if getattr(t, metric) else "0" for t in c.trials.values()
                    )
                    assert bits.count("1") == old["passages"][k][metric]
                    row[metric].append(bits)
                assert len(c.trials) == old["passages"][k]["total"]
    for cases in groups.values():
        for row in cases.values():
            shapes = row.pop("shapes")
            row["support"] = labels([s[0] for s in shapes])
            row["graph"] = labels(shapes)
            assert [label == 0 for label in row["graph"]] == row.pop("v1_structure")
    return groups


def agreement(labels):
    return {
        "equal_pairs": sum(a == b for row in labels for a, b in combinations(row, 2)),
        "unanimous": sum(len(set(row)) == 1 for row in labels),
        "two_to_one": sum(len(set(row)) == 2 for row in labels),
        "all_distinct": sum(len(set(row)) == 3 for row in labels),
        "runs_matching_reference": sum(row.count(0) for row in labels),
        "passages_any_match": sum(0 in row for row in labels),
        "passages_unanimous_match": sum(row == [0, 0, 0] for row in labels),
    }


def filter_stats(rows, threshold):
    """A passage contributes once, averaging only readings in the agreeing cluster."""
    selected = []
    for r in rows:
        ids = r["graph"]
        keep = [i for i, label in enumerate(ids) if ids.count(label) >= threshold]
        if keep:
            scores = [rate(r["passed"][i]) for i in keep]
            selected.append((ids[keep[0]] == 0, mean(scores)))
    return {
        "passages_kept": len(selected),
        "structure_matches": sum(hit for hit, _ in selected),
        "zero_passes": sum(x == 0 for _, x in selected),
        "perfect": sum(x == 1 for _, x in selected),
        "macro": mean(x for _, x in selected) if selected else None,
    }


def rate(bits):
    return bits.count("1") / len(bits)


def arm_stats(cases, which):
    rows = [{k: r[k][which] for k in ("graph", "support", "passed", "paths")} for r in cases]
    scores = [[rate(bits) for bits in r["passed"]] for r in rows]
    n = len(rows)
    out = {
        "passages": n,
        "pairs": 3 * n,
        "runs": 3 * n,
        "probes_per_run": sum(len(r["probes"]) for r in cases),
        "graph": agreement([r["graph"] for r in rows]),
        "support": agreement([r["support"] for r in rows]),
        "unanimous_filter": filter_stats(rows, 3),
        "majority_filter": filter_stats(rows, 2),
        "macro": mean(map(mean, scores)),
        "best_complete_reading_macro": mean(map(max, scores)),
        "no_run_passes_any_probe": sum(max(s) == 0 for s in scores),
        "no_run_passes_any_probe_by_distinct_graphs": {
            str(i): sum(
                len(set(r["graph"])) == i and max(s) == 0
                for r, s in zip(rows, scores, strict=True)
            )
            for i in (1, 2, 3)
        },
    }
    for metric in ("passed", "paths"):
        out[metric + "_probes_never_matched"] = sum(
            "1" not in probe for r in rows for probe in zip(*r[metric], strict=True)
        )
    return out


def compute(groups):
    result = {}
    frozen = read(BASE / "final-results.json")
    for name, n in GROUPS.items():
        if name in ("separate", "joint"):
            rows = [
                r
                for k, r in groups["validation"].items()
                if (k[1] in "123") == (name == "separate")
            ]
        else:
            rows = list(groups[name].values())
        assert len(rows) == n
        item = {}
        for i, (arm, side) in enumerate(ARMS.items()):
            arm_data = arm_stats(rows, slice(3 * i, 3 * i + 3))
            assert abs(arm_data["macro"] - frozen[side][name]["macro"]["passed"]) < 1e-12
            item[arm] = arm_data
        counts = [len(set(r["graph"])) for r in rows]
        item["both_arms"] = {
            "passages": n,
            "distinct_graph_counts": {str(i): counts.count(i) for i in range(1, 7)},
            "passages_with_shared_graph": sum(
                bool(set(r["graph"][:3]) & set(r["graph"][3:])) for r in rows
            ),
            "passages_no_pass": sum(not any("1" in s for s in r["passed"]) for r in rows),
            "best_complete_reading_macro": mean(max(map(rate, r["passed"])) for r in rows),
        }
        result[name] = item
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    groups = replay()
    summary = compute(groups)
    cases = "".join(
        json.dumps({"group": group, "passage": k, **row}, sort_keys=True, separators=(",", ":"))
        + "\n"
        for group, rows in sorted(groups.items())
        for k, row in sorted(rows.items())
    )
    for name, text in (("results.json", dump(summary)), ("passages.jsonl", cases)):
        path = HERE / name
        if args.check:
            if path.read_text() != text:
                raise SystemExit(f"Replay differs from {name}")
            print("Verified", name)
        else:
            path.write_text(text)


if __name__ == "__main__":
    main()
