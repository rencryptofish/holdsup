"""Resolve a hypothetical library count each way in separate reviews."""

import json
from pathlib import Path

from holdsup import Analyzer
from holdsup.explanations import compare_explanation_readings

HERE = Path(__file__).resolve().parent


def load(name):
    return json.loads((HERE / f"{name}.json").read_text(encoding="utf-8"))


def compare():
    argument, review = load("argument"), load("review")
    readings = {"initial": Analyzer(argument, review)}
    for name, stance in [("full_again", "supports"), ("seats_free", "contradicts")]:
        finding = {
            "id": "followup",
            "claim": "repeats",
            "stance": stance,
            "source": "Hypothetical count on two ordinary Sundays",
        }
        revised = {**review, "evidence": [*review["evidence"], finding]}
        readings[name] = Analyzer(argument, revised)
    return compare_explanation_readings(readings, load("explanations"))


if __name__ == "__main__":
    result = compare()
    for name, row in result.results.items():
        print(f"{name:12} {row.observations['repeats'].state:8} {', '.join(row.compatible)}")
