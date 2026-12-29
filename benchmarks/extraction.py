"""Offline mutation benchmark. No model calls or expert performance claims."""

import argparse
import json
from pathlib import Path

from holdsup import ExtractionQuery, ExtractionSet, grade_extractions


def fixture():
    dataset = ExtractionSet.from_json(Path(__file__).with_suffix(".json").read_bytes())
    guesses = {
        k: p.readings["primary"].model_copy(deep=True)
        for k, p in dataset.cases.items()
        if p.split == "held_out"
    }
    schedule = guesses["schedule"]
    schedule.claims["data"].meaning.quantifier = "all"
    schedule.claims["data"].meaning.period = "week"
    schedule.claims["data"].proposition = "All workshops filled during the week."
    schedule.claims["conclusion"].meaning.modality = "certain"
    schedule.claims["conclusion"].proposition = "The series will expand."
    schedule.steps["expand"].premises = ["data"]
    schedule.steps["staffing"] = schedule.steps["expand"].model_copy(
        update={"premises": ["staff"]}
    )
    rooms = guesses["rooms"]
    rooms.objections = {}
    rooms.claims["objection"].speaker = "Lena"
    guesses["canopy"] = dataset.cases["canopy"].readings["alternative"]
    return ExtractionQuery(dataset=dataset, predictions=guesses)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--export", action="store_true", help="print the input for holdsup grade"
    )
    args = parser.parse_args()
    spec = fixture()
    if args.export:
        print(spec.model_dump_json(indent=2, exclude_none=True, exclude_defaults=True))
    else:
        report = grade_extractions(spec)
        print(
            json.dumps(
                {
                    "exact": report.exact,
                    "total": report.total,
                    "errors": report.error_counts,
                    "closest": {k: v.reading for k, v in report.closest.items()},
                },
                indent=2,
            )
        )
