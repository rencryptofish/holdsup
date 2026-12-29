"""Compare writing tests with the same source and graph task without tests."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean

from checked_study import ROOT, answers
from reader_study import BASE, SEEDS, combine, comparison, digest, dump, pools, read, summarize

from holdsup import extract_passage, score_fidelity

HERE = BASE / "ablation"


def short_runs(group):
    raw = answers(group, "D", ablation=True)
    suite = pools(group)[group]
    for n in range(1, len(SEEDS) + 1):
        graphs = {}
        chars = 0
        for k, t in suite.passages().items():
            submission = raw[n, (group, k)]
            if submission is None:
                continue
            chars += len(json.dumps(submission, ensure_ascii=False))
            if not isinstance(submission, dict) or submission.keys() != {
                "interpretation",
                "graph",
            }:
                continue
            if (
                not isinstance(submission["interpretation"], str)
                or not submission["interpretation"].strip()
            ):
                continue
            result = extract_passage(t, responses={"D": submission["graph"]})
            if result.readings["D"] is not None:
                graphs[k] = result.readings["D"]
        yield n, suite, graphs, chars


def compare(group):
    src = HERE / group
    checked = read(ROOT / group / "results.json")[group]
    first = checked["D"]
    simple = {"runs": []}
    for _n, suite, graphs, chars in short_runs(group):
        score = score_fidelity(suite, {"predictions": graphs})
        assert score.suite_revision == checked["suite"]
        simple["runs"].append(
            {
                "chars": chars,
                "revision": score.prediction_revision,
                "summary": summarize(score),
                "passages": {
                    k: {
                        "passed": c.passed.count,
                        "total": c.passed.total,
                        "paths": sum(t.paths for t in c.trials.values()),
                        "verdicts": sum(t.verdicts for t in c.trials.values()),
                        "status": c.status,
                    }
                    for k, c in score.cases.items()
                },
            }
        )
    simple["aggregate"] = combine([r["summary"] for r in simple["runs"]])
    paired = {
        m: comparison({group: simple}, {group: first}, group, m)
        for m in ("passed", "paths", "verdicts")
    }
    sections = {}
    for label in ["all", "separate", "joint"] if group == "validation" else ["all"]:
        sections[label] = {}
        for name, arm in [
            ("no_tests", simple),
            ("with_tests", first),
            ("final", checked["final"]),
        ]:
            items = [
                v
                for r in arm["runs"]
                for k, v in r["passages"].items()
                if label == "all" or (k[1] in "123") == (label == "separate")
            ]
            row = {m: mean(q[m] / q["total"] for q in items) for m in paired}
            row.update(invalid=sum(q["status"] != "scored" for q in items))
            sections[label][name] = row
            print(group, label, name, *(f"{row[m]:.2%}" for m in paired), row["invalid"])
    totals = {
        "no_tests": sum(r["chars"] for r in simple["runs"]),
        "with_tests": sum(
            x["calls"].get("D", {}).get("chars", 0)
            for r in checked["checks"]
            for x in r.values()
        ),
    }
    return {
        "suite": score.suite_revision,
        "sha256": digest((src / "drafts.json").read_bytes()),
        "no_tests": simple,
        "paired": paired,
        "sections": sections,
        "response_chars": totals,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "seal", "score", "check"))
    parser.add_argument("collection", choices=("prospective", "validation"))
    parser.add_argument("folder", type=Path, nargs="?")
    args = parser.parse_args()
    if args.command in ("prepare", "seal"):
        if not args.folder:
            parser.error("missing folder")
        answers(
            args.collection, "D", args.folder, prepare=args.command == "prepare", ablation=True
        )
    else:
        file = HERE / args.collection / "results.json"
        output = compare(args.collection)
        if args.command == "check":
            if read(file) != output:
                raise SystemExit("ablation scores changed")
        else:
            file.write_text(dump(output))
