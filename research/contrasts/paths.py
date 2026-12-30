"""Freeze the guarded choices, then evaluate against the external annotations."""

from __future__ import annotations

import argparse
from fractions import Fraction
from pathlib import Path
from statistics import mean

from contrast_scores import _summary
from prepare import HERE, WORK, proposals, read, save
from roles import datasets
from second import align, merged_readings, readings, run, subset

from benchmarks.fidelity_microtexts import evaluate
from holdsup import guard_paths

SCOPES = ("same_roots", "shared_roots")


def freeze(work):
    output = {}
    for group in ("both", "second", "merged"):
        folder = work / group
        records = (
            read(folder / "ballots.json")
            if group == "both"
            else read(HERE / f"{group}.ballots.json")
        )
        review = read(folder / "review.json")["rows"]
        items = {}
        for key, rec in review.items():
            row = items[key] = {
                "choice": rec["choice"],
                "same_roots": "ensemble",
                "shared_roots": "ensemble",
            }
            if not rec["questions"]:
                continue
            prior = read(folder / "private" / (key + ".json"))
            record = records[key]
            assert record["plan"] == prior["plan"]["revision"]
            for scope in SCOPES:
                result = guard_paths(
                    {
                        "review": {
                            "request": prior["request"],
                            "plan": prior["plan"],
                            "ballots": record["ballots"],
                            "adjudicator": record.get("adjudicator"),
                        },
                        "baseline": "ensemble",
                        "scope": scope,
                    }
                )
                assert (result.decision.selected or "ensemble") == rec["choice"]
                row[scope] = result.reading
                if result.comparison is not None:
                    row["role_changes"] = len(result.comparison.pairs[0].role_changes)
                    row["targets"] = len(result.comparison.cases)
                    row["direct"] = len(result.direct_questions)
        output[group] = items
        print(
            group,
            {
                k: sum(entry[k] != "ensemble" for entry in items.values())
                for k in (*SCOPES, "choice")
            },
        )
    save(work / "paths.json", output)


def _path_summary(report):
    """Count matching paths independently of verdicts, then weight passages equally."""
    rates = [
        Fraction(sum(t.paths for t in case.trials.values()), len(case.trials))
        for case in report.cases.values()
    ]
    return {"paths": report.summary.paths.model_dump(), "macro_paths": float(mean(rates))}


def score(work):
    choices = read(work / "paths.json")
    data = datasets(work)
    combined = subset(work / "arg-microtexts-part2", "multiple")
    samples = {
        "both": (proposals(), data["old"][0]),
        "second": (readings(), data["second"][0]),
        "merged": (merged_readings(), {k: align(v) for k, v in combined.items()}),
    }
    output = {}
    for group, (models, roots) in samples.items():
        assert roots.keys() == choices[group].keys()
        rows = choices[group]
        submissions = {"ensemble": models["ensemble"]}
        submissions.update(
            {s: {k: models[v[s]][k] for k, v in rows.items()} for s in ("choice", *SCOPES)}
        )
        runs = {}
        for name, values in submissions.items():
            if values == models["ensemble"] and "ensemble" in runs:
                runs[name] = runs["ensemble"]
            elif group == "both":
                runs[name] = evaluate(roots, values, "held_out")
            elif group == "merged":
                runs[name] = run(
                    roots,
                    values,
                    name="merged_contrast",
                    rationale="Explicit thesis with supplied multi-span alignment.",
                )
            else:
                runs[name] = run(roots, values)
        assert len({r.suite_revision for r in runs.values()}) == 1
        output[group] = {
            "suite_revision": runs["ensemble"].suite_revision,
            "summary": {
                k: {
                    **_summary(v, roots, submissions[k], runs["ensemble"], models["ensemble"]),
                    **_path_summary(v),
                }
                for k, v in runs.items()
            },
            "passes": {
                k: {name: r.cases[k].passed.count for name, r in runs.items()} for k in roots
            },
        }
        print(group, {k: v.summary.score for k, v in runs.items()}, flush=True)
    save(work / "paths.scores.json", output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "score"))
    parser.add_argument("--work", default=WORK, type=Path)
    args = parser.parse_args()
    (freeze if args.stage == "freeze" else score)(args.work)
