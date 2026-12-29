"""Offline minimal pairs for extraction fidelity. No model accuracy estimate."""

import argparse
import json
from pathlib import Path

from holdsup import ExtractionQuery, ExtractionSet, grade_extractions

VARIANTS = {
    "paraphrase": {
        "schedule": "With those two conditions, the Sunday series might expand.",
        "canopy": "For these reasons we ought to plant trees.",
        "rooms": "So we ought to rent them.",
    },
    "reversal": {
        "schedule": "With those two conditions, the Sunday series may shrink.",
        "canopy": "For these reasons we should remove the trees.",
        "rooms": "So we should decline to rent them.",
    },
    "review": {
        "schedule": "Given both requirements, the Sunday program has room to grow.",
        "canopy": "Those benefits justify planting trees.",
        "rooms": "We should lease the rehearsal rooms.",
    },
}


def fixture(variant):
    data = ExtractionSet.from_json(Path(__file__).with_name("extraction.json").read_bytes())
    guesses = {
        k: p.readings["primary"].model_copy(deep=True)
        for k, p in data.cases.items()
        if p.split == "held_out"
    }
    for name, sentence in VARIANTS[variant].items():
        guess = guesses[name]
        guess.claims[guess.thesis].proposition = sentence
    return ExtractionQuery(dataset=data, predictions=guesses)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--export", choices=list(VARIANTS), help="print input for holdsup grade"
    )
    args = parser.parse_args()
    if args.export:
        print(
            fixture(args.export).model_dump_json(
                indent=2, exclude_none=True, exclude_defaults=True
            )
        )
    else:
        print(
            json.dumps(
                {
                    v: grade_extractions(fixture(v)).model_dump(
                        exclude={"closest", "per_reading"}
                    )
                    for v in VARIANTS
                },
                indent=2,
            )
        )
