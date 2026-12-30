"""Check identical target spans across whole-series readings, plus a scope sensitivity."""

from __future__ import annotations

import argparse

from archive import responses
from cached import memoize_locations
from probes import solve_pair
from sources import HERE, read, save

from holdsup import Analyzer, Argument, check_grounding
from holdsup.passage_checks import _run_tests, _TestPlan

# Declared on inspection of the graphs. Each column refers to the same source sentence.
IDS = {
    "A": {
        "forecast": "super",
        "role": "agi",
        "compression": "decade",
        "stages": "gradual",
        "government": "project",
    },
    "B": {
        "forecast": "byDecade",
        "role": "earlyAGI",
        "compression": "compression",
        "stages": "gradual",
        "government": "project",
    },
    "C": {
        "forecast": "superintelligence",
        "role": "agi",
        "compression": "decade",
        "stages": "later",
        "government": "project",
    },
}


def inspect(g, ids):
    engine = Analyzer(g, timeout_ms=60000)
    report = {}
    for target, c in (
        ("forecast", "role"),
        ("forecast", "compression"),
        ("forecast", "stages"),
        ("government", "forecast"),
        ("thesis", "government"),
        ("thesis", "forecast"),
    ):
        y, x = g.thesis if target == "thesis" else ids[target], ids[c]
        report[f"{target}/{c}"] = solve_pair(g, engine, y, x)
    return report


def calculate():
    data = {"targets": IDS, "original": {}, "sensitivity": {}}
    anchors = {}
    for key, ids in IDS.items():
        with memoize_locations():
            case = responses("series", key, capture=False)
            g = case.argument
            spans = check_grounding(g)
            for name, cid in ids.items():
                row = spans[cid]
                assert row.location == "unique"
                at = [row.start, row.end]
                if anchors.setdefault(name, at) != at:
                    raise ValueError(f"Different spans for {name}")
            report = inspect(g, ids)
            data["original"][key] = report
            print(key, {k: v["coverage"] for k, v in report.items()}, flush=True)
            # A narrow alternative, never used as a replacement gold label. A claim
            # contains an explicit expectation followed by a weaker illustration.
            if key == "C":
                assert spans["tail"].blocked
                before = g.model_dump(exclude_none=True)
                tag = before["claims"]["tail"].pop("meaning")
                assert tag == {"modality": "likely", "unresolved": []}, tag
                without = Argument.model_validate(before)
                assert without.claims["tail"].quote == g.claims["tail"].quote
                revised = inspect(without, ids)
                draft = case.readings["D"]
                trial = _run_tests(
                    without, _TestPlan(interpretation=draft.interpretation, tests=draft.tests)
                )
                data["sensitivity"] = {
                    "arm": "C",
                    "claim": "tail",
                    "removed": tag,
                    "original_issues": [i.model_dump() for i in spans["tail"].issues],
                    "new_issues": [
                        i.model_dump() for i in check_grounding(without)["tail"].issues
                    ],
                    "draft_checks": trial.observed,
                    "issues": trial.issues,
                    "tests": revised,
                }
                print(
                    "C without the disputed annotation",
                    {k: v["coverage"] for k, v in revised.items()},
                    flush=True,
                )
    data["anchors"] = anchors
    return data


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = calculate()
    if args.write:
        save(HERE / "scope.json", result)
    elif read(HERE / "scope.json") != result:
        raise ValueError("Scope test changed")
