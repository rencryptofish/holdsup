"""Measure cross-annotation agreement on the exact same frozen texts."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from statistics import mean

from holdsup import score_fidelity

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from authoring import build  # noqa: E402
from reader_study import BASE, digest, dump, graph_runs, pools, read  # noqa: E402

ARMS = ("original", "a", "b", "c")


def contents(prose):
    return [
        {"topic": case.topic, "genre": case.genre, "text": case.reference.source.text}
        for case in prose.cases.values()
    ]


def suites():
    recorded = pools("validation")["validation"]
    result = {"original": recorded}
    for arm in ARMS[1:]:
        sources = [HERE / arm / f"author{n}.json" for n in range(1, 7)]
        variant = build(sources, name=f"annotation_{arm}", prefix="v")
        if contents(variant) != contents(recorded):
            raise ValueError("prose changed")
        if arm == "c" and any(
            sum(c.origin == "reconstructed" for c in v.reference.claims.values()) > 1
            for v in variant.cases.values()
        ):
            raise ValueError("one-implicit instruction violated")
        result[arm] = variant
    return result


def aggregate(reports):
    out = {}
    for group in ("all", "separate", "joint"):
        rows = [
            c
            for result in reports
            for k, c in result.cases.items()
            if group == "all" or (k[1] in "123") == (group == "separate")
        ]
        assert len(rows) == (42 if group == "all" else 21) * len(reports)
        out[group] = {
            label: mean(
                sum(getattr(t, label) for t in row.trials.values()) / len(row.trials)
                for row in rows
            )
            for label in ("passed", "paths", "verdicts", "meaning")
        }
        out[group]["structure_exact"] = mean(
            bool(c.reading and c.reading.structure_exact) for c in rows
        )
        out[group]["invalid"] = sum(row.status != "scored" for row in rows)
    return out


def run():
    material = suites()
    graphs = {
        name: [{k: c.reference for k, c in s.cases.items()}] for name, s in material.items()
    }
    for reader in ("roles", "grounded"):
        graphs[reader] = [g["M"] for _, _, _, g, _ in graph_runs(BASE / "validation" / reader)]
        assert len(graphs[reader]) == 3
    rows = {}
    for key, ref in material.items():
        report = {}
        counts = {}
        for group in ("separate", "joint"):
            cases = [
                r for cid, r in ref.cases.items() if (cid[1] in "123") == (group == "separate")
            ]
            counts[group] = dict(
                Counter(
                    {
                        "implicit": sum(
                            c.origin == "reconstructed"
                            for r in cases
                            for c in r.reference.claims.values()
                        ),
                        "steps": sum(len(r.reference.steps) for r in cases),
                        "objections": sum(len(r.reference.objections) for r in cases),
                        "probes": sum(len(r.probes) for r in cases),
                    }
                )
            )
        for reader, batches in graphs.items():
            if key == reader:
                continue
            replays = [score_fidelity(ref, {"predictions": r}) for r in batches]
            measurements = aggregate(replays)
            report[reader] = {
                "metrics": measurements,
                "revisions": [r.prediction_revision for r in replays],
                "by_case": {
                    k: mean(r.cases[k].passed.rate for r in replays) for k in ref.cases
                },
            }
            print(
                key,
                reader,
                *(f"{m['passed']:.2%}/{m['paths']:.2%}" for m in measurements.values()),
                flush=True,
            )
        rows[key] = {
            "measurements": report,
            "counts": counts,
            "suite": replays[0].suite_revision,
        }
    return {
        "sha256": {
            str(k.relative_to(HERE)): digest(k.read_bytes())
            for k in sorted(HERE.glob("*/author*.json"))
        },
        "results": rows,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    output = HERE / "results.json"
    data = run()
    if args.check:
        if data != read(output):
            raise SystemExit("different agreement figures")
    else:
        output.write_text(dump(data))
