"""Test the fixed combination of dependency instructions and checked answers."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from checked_study import answers
from reader_study import BASE, SEEDS, combine, comparison, digest, dump, pools, read, summarize

from holdsup import score_fidelity
from holdsup.passage_checks import _evaluate

HERE = BASE / "blend"


def generate(collection):
    submissions = answers(collection, "D", blend=True)
    for g, suite in pools(collection).items():
        for n in range(1, len(SEEDS) + 1):
            graphs = {}
            issues = {}
            ntests = 0
            for k, src in suite.passages().items():
                obj = submissions[n, (g, k)]
                try:
                    response = _evaluate(src, json.dumps(obj, ensure_ascii=False))
                except ValueError as e:
                    issues[k] = [str(e).splitlines()[0]]
                    continue
                ntests += len(response.tests)
                if response.issues:
                    issues[k] = response.issues
                graphs[k] = response.argument
            yield g, suite, n, graphs, issues, ntests


def compare(collection):
    control = read(
        BASE / ("prospective" if collection == "prospective" else "") / "suggestions.json"
    )
    checks = read(BASE / "self-check" / collection / "results.json")
    result = {
        "hashes": {
            str(p.relative_to(HERE)): digest(p.read_bytes())
            for p in (
                HERE / "plan.md",
                HERE / "extra.txt",
                HERE / collection / "settings.json",
                HERE / collection / "drafts.json",
            )
        }
    }
    for g, s, n, graphs, issues, ntests in generate(collection):
        data = result.setdefault(g, {"runs": []})
        scored = score_fidelity(s, {"predictions": graphs})
        assert scored.suite_revision == checks[g]["suite"]
        data["suite"] = scored.suite_revision
        data["runs"].append(
            {
                "summary": summarize(scored),
                "revision": scored.prediction_revision,
                "consistency_issues": issues,
                "test_count": ntests,
                "passages": {
                    k: {
                        "passed": r.passed.count,
                        "total": r.passed.total,
                        "paths": sum(t.paths for t in r.trials.values()),
                        "verdicts": sum(t.verdicts for t in r.trials.values()),
                        "status": r.status,
                    }
                    for k, r in scored.cases.items()
                },
            }
        )
        if n == 3:
            a = data["aggregate"] = combine([r["summary"] for r in data["runs"]])
            print(
                g,
                *(f"{a[k]:.2%}" for k in ("macro", "macro_path", "macro_verdict")),
                a["false_accepts"],
                a["decisive_correct"],
                "issues",
                sum(len(r["consistency_issues"]) for r in data["runs"]),
            )
            existing = control if g == "prospective" else control["roles"][g]
            for label, reader in [
                ("roles", existing["options"]["original"]),
                ("checked", checks[g]["final"]),
            ]:
                p = data.setdefault("paired", {})[label] = {
                    k: comparison({g: reader}, result, g, k)
                    for k in ("passed", "paths", "verdicts")
                }
                print(label, *(f"{m['mean']:+.2%}" for m in p.values()))
            p = data["paired"]["roles"]
            if collection == "known":
                data["screen"] = (
                    p["passed"]["mean"] >= (0.15 if g == "natural" else 0)
                    and p["paths"]["mean"] > 0
                )
            elif collection != "transfer":
                data["screen"] = p["passed"]["mean"] >= 0 and p["paths"]["mean"] >= -0.03
    return result


def eligible(collection):
    screens = [] if collection == "known" else ["known"]
    if collection == "transfer":
        screens.extend(["prospective", "validation"])
    for previous in screens:
        records = read(HERE / previous / "results.json")
        if not all(x["screen"] for k, x in records.items() if k != "hashes"):
            raise ValueError(f"Combined prompt did not clear {previous}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("prepare", "seal", "score", "check"))
    cli.add_argument("collection", choices=("known", "prospective", "validation", "transfer"))
    cli.add_argument("folder", type=Path, nargs="?")
    args = cli.parse_args()
    eligible(args.collection)
    if args.command in ("prepare", "seal"):
        if not args.folder:
            cli.error("folder required")
        answers(
            args.collection, "D", args.folder, prepare=args.command == "prepare", blend=True
        )
    else:
        target = HERE / args.collection / "results.json"
        output = compare(args.collection)
        if args.command == "check":
            if read(target) != output:
                raise SystemExit("different results")
        else:
            target.write_text(dump(output))
