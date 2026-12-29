"""Counterexamples for proposed editorial attribution moves."""

import json
from pathlib import Path

import pytest
from wording_review import propose_reports

from holdsup import Argument

LINE = "The clerk says the account is closed."


def graph(text=LINE, quote=LINE, speaker="clerk", narrator=None, **extra):
    return Argument.from_extraction(
        {
            "claims": {
                "c": {"quote": quote, "proposition": quote, "speaker": speaker, **extra}
            },
            "thesis": "c",
            "steps": {},
        },
        source={"text": text, "speaker": narrator},
    )


def test_explicit_report_is_reversible():
    original = graph("It is late. " + LINE)
    before = original.model_dump()
    proposed, (edit,) = propose_reports(original)
    assert original.model_dump() == before
    assert original.source.text[edit.start : edit.end] == edit.speaker == "clerk"
    assert proposed.claims[edit.claim].speaker is None
    proposed.claims[edit.claim].speaker = edit.speaker
    assert proposed == original


@pytest.mark.parametrize(
    "changes",
    [
        {"text": "Ada: " + LINE},
        {"text": "If true, " + LINE},
        {"text": LINE + " " + LINE},
        {"text": LINE + ' "Very well," I answered.'},
        {"speaker": "manager"},
        {"narrator": "Ada"},
        {"proposition": "The account is closed."},
        {"meaning": {"attribution": "The clerk"}},
        {"meaning": {"unresolved": ["attribution"]}},
        {"qualifier": "apparently"},
    ],
)
def test_skip_when_ambiguous_or_already_attributed(changes):
    original = graph(**changes)
    assert propose_reports(original) == (original, [])


@pytest.mark.parametrize(
    "line",
    [
        "Ada told the clerk the account is closed.",
        "The clerk\u2019s assistant reported a delay.",
    ],
)
def test_listener_or_possessor_is_not_the_reporting_subject(line):
    original = graph(line, line)
    assert propose_reports(original) == (original, [])


def test_archived_statistics():
    results = json.loads(Path(__file__).with_name("replay.json").read_bytes())
    assert len(results) == 6
    for profiles in results.values():
        baseline = profiles["as_read"]
        for run in profiles.values():
            assert run["lost"] == run["meaning_lost"] == 0
            assert run["passed"] == baseline["passed"] + run["gained"]
            assert run["probes"] == baseline["probes"]
    assert results["roles/transfer"]["both"]["gained"] == 65
    assert results["focused/existing"]["as_read"]["wording_alone"] == 33
