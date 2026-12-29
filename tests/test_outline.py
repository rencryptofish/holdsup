import json
from pathlib import Path

import pytest

from holdsup import (
    Argument,
    Outline,
    PassageInput,
    Source,
    extract_outline,
    sentence_claims,
)
from holdsup.cli import main

TEXT = """Pat: We qualify for a booth.
Pat: We paid the fee.
Pat: Our address is local.
Kim: Local applicants who paid qualify.
Jo: The transaction was canceled.
Pat: There have been no cancellations.
An unrelated note."""


def test_quotes_speakers_and_stated_warrant():
    graph = Outline(outline="1 2+3>1@4 5?2 6!5").argument(TEXT)
    assert graph.thesis == "c1"
    assert graph.steps["s1"].premises == ["c2", "c3"]
    assert graph.steps["s1"].warrant_quote == "Local applicants who paid qualify."
    assert graph.steps["s1"].warrant_origin == "stated"
    assert graph.claims["c5"].speaker == "Jo"
    assert set(graph.claims) == {"c1", "c2", "c3", "c5", "c6"}
    assert graph.source.text == TEXT
    assert graph.objections["o1"].kind == "undermine"
    assert graph.objections["o2"].target == "c5"


def test_shared_prerequisites_multiple_targets_and_via():
    source = Source(
        text="We should leave. The ferry is here. The tide is low. The boat is here. The alarm rang. It is unsafe. The sensor failed.",
        speaker="Dee",
    )
    graph = Outline(outline="1 2+3>1 3+4>1 5>6 6!1/s3 7~s3").argument(source)
    assert graph.steps["s1"].premises == ["c2", "c3"]
    assert graph.steps["s2"].premises == ["c3", "c4"]
    assert graph.claims == sentence_claims(source)
    assert graph.claims["c2"].speaker == "Dee"
    assert graph.objections["o1"].via == "s3"
    assert graph.objections["o2"].target == "s3"
    assert graph.objections["o2"].kind == "undercut"


@pytest.mark.parametrize(
    "value",
    [
        "",
        "0",
        "8",
        "1 2+2>1",
        "1 2>1 2>1 3~s1",
        "1 2+3>1@4 3+2>1@4",
        "1 2>1 1>2",
        "1 2>1@2",
        "1 2>1@1",
        "1 2>1@8",
        "1 2~1",
        "1 2!2",
        "1 2~s2",
        "1 2>1 3!1/s1",
        "1 2>8",
        "1 2!3/",
        "1 2>1^3",
        "1 2>1 /s1",
    ],
)
def test_errors(value):
    with pytest.raises(ValueError):
        Outline(outline=value).argument(TEXT)


def test_repeated_sentences_keep_the_correct_selector():
    src = "We paid. The club can enter. We paid."
    step = Outline(outline="2 3>2").argument(src)
    assert step.claims["c3"].selector.prefix.strip() == "We paid. The club can enter."


def test_reader_and_stored_answer_and_failure_log():
    prompt = extract_outline(TEXT, examples=True).pending["D"]
    assert "Both venues" in prompt and "We qualify" in prompt
    assert "Both venues" not in extract_outline(TEXT).pending["D"]
    raw = '{"outline":"1 2+3>1@4 5?2 6!5"}'
    calls = []

    def model(text):
        calls.append(text)
        return raw

    run = extract_outline(TEXT, model, examples=True)
    assert calls == [prompt] and run.readings["D"]
    assert run.readings == extract_outline(TEXT, responses={"D": raw}).readings
    for data in [
        '{"outline":"1", "outline":"2"}',
        {"outline": "1", "grants": ["1"]},
        {"outline": "1 22~s1"},
    ]:
        submit = extract_outline(TEXT, responses={"D": data})
        assert submit.readings == {"D": None} and submit.calls[0].error


def test_cli(capfd):
    path = Path(__file__).parents[1] / "examples/outline.json"
    job = PassageInput.from_json(path.read_bytes())
    assert main(["extract", str(path), "--outline", "--examples", "--argument", "D"]) == 0
    observed = Argument.from_json(capfd.readouterr().out)
    assert observed == Outline.model_validate(job.responses["D"]).argument(job.source)
    assert main(["extract", str(path), "--examples"]) == 2
    assert "requires --outline" in capfd.readouterr().err
    assert main(["extract", str(path), "--target-first", "--outline"]) == 2
    assert "requires --sentences" in capfd.readouterr().err
    assert main(["schema", "outline"]) == 0
    assert json.loads(capfd.readouterr().out)["title"] == "Outline"
