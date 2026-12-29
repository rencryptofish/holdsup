"""Safety checks for the reviewed metadata proposals."""

import json
from pathlib import Path

import pytest
from metadata import propose

from holdsup import Argument


def graph(text, *, quote=None, speaker=None, attributed=None, meaning=None):
    return Argument.from_extraction(
        {
            "thesis": "q",
            "claims": {
                "q": {
                    "quote": quote or text,
                    "proposition": quote or text,
                    "speaker": attributed,
                    "meaning": meaning,
                }
            },
            "steps": {},
        },
        source={"text": text, "speaker": speaker},
    )


def test_report_retains_proposed_attribution_without_modifying_quote():
    text = "A resident says the council made a mistake."
    g = graph(text, attributed="A resident")
    observed = propose(g)
    assert observed.attributed_sources == {"q": "A resident"}
    assert observed.reading.claims["q"].speaker is None
    assert observed.reading.claims["q"].quote == text
    assert g.claims["q"].speaker == "A resident"


@pytest.mark.parametrize(
    "text,quote",
    [
        ("Ada: We have enough paper.", "We have enough paper."),
        ('"We have enough paper," Ada said.', None),
        ("The printer works. The printer works.", "The printer works."),
        ("We may need a printer.", "need a printer."),
        ("[Ada] We can hire one.", None),
    ],
)
def test_leave_dialogue_and_uncertain_spans_alone(text, quote):
    g = graph(text, quote=quote, attributed="Ada")
    assert propose(g).reading == g


def test_explicit_source_and_meaning_take_priority():
    text = "We hypothesize that prices will fall this winter."
    for g in (graph(text, speaker="Ada"), graph(text, meaning={"modality": "possible"})):
        assert propose(g).reading == g
    observation = propose(graph(text))
    assert observation.conjectures == ["q"]
    assert observation.reading.claims["q"].meaning.modality == "plausible"


@pytest.mark.parametrize(
    "text",
    [
        "I suspect my neighbor of making those noises.",
        "I suspect the printer may work this time.",
        "I suspect the printer does not work.",
        "I suspect a leak.",
    ],
)
def test_skip_accusations_nested_or_ambiguous_certainty(text):
    g = graph(text)
    assert propose(g).reading == g


def test_frozen_interventions():
    outcomes = json.loads(Path(__file__).with_name("results.json").read_bytes())
    for suite in outcomes.values():
        a = suite["aggregate"]
        baseline = a["as_read"]["counts"]
        for r in a.values():
            assert r["counts"]["lost"] == 0
            assert r["counts"]["total"] == baseline["total"]
            assert r["counts"]["passed"] == baseline["passed"] + r["counts"]["gained"]
    target = outcomes["gpt-6.3/natural/roles/M"]["aggregate"]
    assert target["as_read"]["counts"]["passed"] == 238
    assert target["both"]["counts"]["passed"] == 267
