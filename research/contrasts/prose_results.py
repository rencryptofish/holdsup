"""Lock the raw-prose choices before loading any v1 answer or score."""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

from prepare import HERE, ROOT, WORK, read, save
from prose_batch import ROLES, roster, suite

from holdsup import ContrastInput, guard_paths, score_fidelity

SCOPES = ("same_roots", "shared_roots")
BASE = "reading_1"


def seal(folder):
    review = read(folder / "review.json")
    votes = read(HERE / f"{folder.name}.ballots.json")
    choices = {}
    for ticket, row in review["rows"].items():
        chosen = row.get("selected") or BASE
        choices[ticket] = {"review": chosen}
        for guard in SCOPES:
            if chosen == BASE:
                choices[ticket][guard] = BASE
                continue
            private = read(folder / "private" / f"{ticket}.json")
            record = votes[ticket]
            result = guard_paths(
                {
                    "baseline": BASE,
                    "scope": guard,
                    "review": {
                        "request": private["request"],
                        "plan": private["plan"],
                        "ballots": record["ballots"],
                        "adjudicator": record.get("adjudicator"),
                    },
                }
            )
            assert result.decision.selected == chosen
            choices[ticket][guard] = result.reading
    save(folder / "choices.json", choices)
    print("Choices SHA256", hashlib.sha256((folder / "choices.json").read_bytes()).hexdigest())


def measure(folder):
    choices = read(folder / "choices.json")
    assert choices == read(HERE / f"{folder.name}.choices.json")
    assert read(folder / "review.json") == read(HERE / f"{folder.name}.review.json")
    sys.path[:0] = [str(HERE.parent / p) for p in ("ensemble", "fidelity-next")] + [
        str(ROOT / "benchmarks")
    ]
    import patch_study as old

    historical, _ = old.project(
        old.studies(), old.load(old.HERE / "patch-predictions.json"), "fresh"
    )
    benchmark = suite()
    data = {"previous_M": historical["natural"]["M"]}
    for name in (*ROLES[1:], "review", *SCOPES):
        data[name] = {"predictions": {}}
    assert choices.keys() == roster().keys()
    for ticket, (name, src) in roster().items():
        raw = read(folder / "private" / f"{ticket}.json")
        graphs = ContrastInput.model_validate(raw["request"]).readings
        assert all(v.source == src for v in graphs.values())
        for role in (*ROLES[1:], "review", *SCOPES):
            key = choices[ticket].get(role, role)
            data[role]["predictions"][name] = old.as_submission(graphs[key])
    outcomes = {k: score_fidelity(benchmark, d, split="held_out") for k, d in data.items()}
    rows, oracle = {}, {}
    for key in sorted(benchmark.cases):
        row = {k: report.cases[key].passed.count for k, report in outcomes.items()}
        row["total"] = outcomes[BASE].cases[key].passed.total
        rows[key] = row
        best = max(ROLES[1:], key=row.get)
        oracle[key] = data[best]["predictions"][key]
    data["oracle"] = {"predictions": oracle}
    report = old.score_prose(
        benchmark,
        "held_out",
        data,
        [(BASE, key) for key in ("review", *SCOPES)] + [("previous_M", "review")],
    )
    prev = old.load(old.HERE / "patch-results.json")["fresh"]["natural"]["readers"]["M"]
    assert prev == report["readers"]["previous_M"]
    assert len(rows) == 24 and report["probes"] == 163
    report["passes"] = rows
    plan = "strong-plan.md" if folder.name == "anchor" else "prose-plan.md"
    report["plan_sha256"] = hashlib.sha256((HERE / plan).read_bytes()).hexdigest()
    for k, values in report["readers"].items():
        print(k, values["macro_fidelity"], values["verdict_agreement"], values["passed"])
    save(folder / "scores.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["seal", "score"])
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--anchor", action="store_true")
    args = parser.parse_args()
    (seal if args.mode == "seal" else measure)(
        args.work / ("anchor" if args.anchor else "prose")
    )
