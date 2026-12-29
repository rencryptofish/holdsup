import json
from importlib.resources import files
from pathlib import Path

import pytest


@pytest.fixture
def case():
    root = Path(__file__).resolve().parents[1] / "examples" / "situational-awareness"

    def load(name):
        return tuple(
            json.loads((root / f"{name}{part}.json").read_text(encoding="utf-8"))
            for part in ("", ".review")
        )

    return load


@pytest.fixture
def library():
    root = files("holdsup").joinpath("data")
    return (
        json.loads(root.joinpath("library.json").read_text(encoding="utf-8")),
        json.loads(root.joinpath("library.review.json").read_text(encoding="utf-8")),
    )


@pytest.fixture
def simple():
    return {
        "thesis": "t",
        "claims": {
            "a": {"proposition": "A survey found broad support."},
            "b": {"proposition": "The budget covers it."},
            "c": {"proposition": "There is a binding agreement."},
            "t": {"proposition": "Adopt the proposal.", "kind": "recommendation"},
        },
        "steps": {
            "joint": {
                "premises": ["a", "b"],
                "conclusion": "t",
                "scheme": "PRACTICAL_REASONING",
            },
            "other": {"premises": ["c"], "conclusion": "t"},
        },
    }


@pytest.fixture
def approval():
    return {
        "relevance": "pass",
        "sufficiency": "pass",
        "warrant": "pass",
        "reason": "A reviewer accepted all three criteria for this example.",
    }
