"""An alternative extractive reader never needs to transcribe or invent claims."""

import json
import random
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from holdsup import (
    Argument,
    GuidedReader,
    PassageResult,
    SentencePlan,
    Source,
    extract_sentences,
    sentence_choices,
    sentence_claims,
)
from holdsup.cli import main
from holdsup.models import locate

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_speaker_and_repeated_quotes():
    text = "Jo: Yes.\nAl: I have doubts.\nAl: Yes."
    rows = sentence_claims(text)
    assert list(rows) == ["c1", "c2", "c3"]
    assert [r.speaker for r in rows.values()] == ["Jo", "Al", "Al"]
    for key in ("c1", "c3"):
        assert rows[key].quote == "Yes."
        assert rows[key].selector
        spans = locate(text, "Yes.", rows[key].selector)
        assert len(spans) == 1
        assert spans[0][0] == (text.index("Yes.") if key == "c1" else text.rindex("Yes."))
    with pytest.raises(ValueError, match="sentence"):
        sentence_claims("Jo:")


def test_compact_graph_keeps_shared_reasons_and_rule():
    source = Source(
        text="We qualify. We live nearby. We study here. We also work here. Residents who study here qualify."
    )
    plan = {
        "thesis": "c1",
        "roles": {"c2": "reason", "c3": "reason", "c4": "reason", "c5": "rule"},
        "steps": [
            {"premises": ["c2", "c3"], "conclusion": "c1", "warrant": "c5"},
            {"premises": ["c2", "c4"], "conclusion": "c1"},
        ],
        "objections": [],
    }
    result = extract_sentences(source, responses={"D": plan})
    assert result == PassageResult.from_json(result.model_dump_json())
    arg = result.readings["D"]
    assert arg.steps["s1"].warrant_quote == "Residents who study here qualify."
    assert arg.steps["s1"].warrant_origin == "stated"
    assert "c5" not in arg.claims and all("c2" in s.premises for s in arg.steps.values())
    for change in (
        {"decisions": []},
        {"roles": {}},
        {"thesis": "absent"},
        {"steps": []},
        {"steps": [{**plan["steps"][0], "warrant": "c4"}, plan["steps"][1]]},
        {"steps": [{**plan["steps"][0], "conclusion": "c2"}, plan["steps"][1]]},
    ):
        bad = extract_sentences(source, responses={"D": plan | change})
        assert bad.calls[0].error and not bad.readings["D"]


def pick(stream, rng):
    fragments = []
    options = next(stream)
    while True:
        assert options and len(options) == len(set(options))
        chosen = rng.choice(options)
        fragments.append(chosen)
        try:
            options = stream.send(chosen)
        except StopIteration:
            return "".join(fragments)


@given(st.integers(0, 2**20), st.booleans())
def test_all_guided_plans_compile(seed, target_first):
    text = "One. Two. Three. Four. Five. Six. Seven. Eight."
    run = extract_sentences(
        text,
        GuidedReader(lambda _, stream: pick(stream, random.Random(seed))),
        target_first=target_first,
    )
    assert not run.calls[0].error, run.calls[0]
    assert run.readings["D"].source.text == text
    assert (
        SentencePlan.from_json(run.calls[0].completion.text).argument(Source(text=text))
        == run.readings["D"]
    )


def test_sentence_cli_and_bounds(capfd):
    with pytest.raises(ValueError, match="16"):
        next(sentence_choices(sentence_claims("A. " * 17)))
    assert "D" in extract_sentences("Keep going.").pending
    assert (
        main(["extract", str(EXAMPLES / "sentences.json"), "--sentences", "--argument", "D"])
        == 0
    )
    graph = Argument.from_json(capfd.readouterr().out)
    assert graph.objections["o2"].target == "c3" and graph.claims["c1"].speaker == "Ari"
    assert main(["extract", str(EXAMPLES / "passage.json"), "--argument", "T"]) == 0
    assert (
        Argument.from_json(capfd.readouterr().out).objections["difference"].kind == "undercut"
    )
    for schema in ["sentence-plan", "stance-reading", "descriptive-reading"]:
        assert main(["schema", schema]) == 0
        assert json.loads(capfd.readouterr().out)["additionalProperties"] is False
