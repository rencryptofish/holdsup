"""Public review exports include unresolved pairs and keep blind outcomes separate."""

import json

import pytest

from holdsup import (
    Adjudications,
    WordingQuestion,
    audit_fidelity,
    load_fidelity_suite,
    score_fidelity,
    wording_questions,
)
from holdsup.cli import main


def pair():
    suite = load_fidelity_suite()
    suite.cases = {k: suite.cases[k] for k in ("dev02", "dev04")}
    a = suite.cases["dev02"].reference.model_copy(deep=True)
    a.claims["claim"].proposition = "We should sell the local radio station."
    b = suite.cases["dev04"].reference.model_copy(deep=True)
    step = b.steps.pop("forecast")
    step.warrant = "People usually buy the products they have booked."
    b.steps["another"] = step
    return suite, {"predictions": {"dev02": a, "dev04": b}}


def test_review_packet_resolves_renamed_steps_without_leaking_outcomes():
    suite, submission = pair()
    rows = wording_questions(suite, submission, split="development")
    assert [(r.passage, r.item, r.target) for r in rows] == [
        ("dev02", "claim", "claim"),
        ("dev04", "forecast", "warrant"),
    ]
    before = score_fidelity(suite, submission, split="development")
    for q in rows:
        assert q.source == suite.cases[q.passage].reference.source
        assert not (
            {"probes", "states", "expected", "observed", "score"} & q.model_dump().keys()
        )
        assert q.left.proposition != q.right.proposition
        assert q.reading == "primary"
    assert {rows[1].left.proposition, rows[1].right.proposition} == {
        "People usually buy the products they have booked.",
        "A reservation predicts a sale when customers follow through.",
    }
    decisions = [
        q.decision(
            equivalent=False,
            reason="The conditions change.",
            reviewed_on="2026-12-29",
            reviewer="Reviewer",
        )
        for q in rows
    ]
    result = audit_fidelity(suite, submission, split="development", decisions=decisions)
    assert result.reviewed_fidelity == result.automatic_fidelity == before.summary.score
    assert score_fidelity(suite, submission, split="development") == before
    with pytest.raises(ValueError, match="decisions"):
        wording_questions(suite, submission | {"decisions": decisions}, split="development")
    submission["predictions"]["dev02"].claims["claim"].proposition += " Now."
    with pytest.raises(ValueError, match="stale"):
        audit_fidelity(suite, submission, split="development", decisions=decisions)


def test_missing_known_and_wrongly_anchored_comparisons_are_excluded():
    suite, submission = pair()
    a = submission["predictions"]["dev02"]
    b = submission["predictions"]["dev04"]
    a.claims["claim"].quote = "the local radio station."
    b.steps["another"].warrant = None
    assert not wording_questions(suite, submission, split="development")
    assert not wording_questions(suite, {"predictions": {"dev02": {}}}, split="development")
    clean = {k: r.reference for k, r in suite.cases.items()}
    assert not wording_questions(suite, {"predictions": clean}, split="development")


def test_review_export_round_trips_and_cannot_consume_a_review(tmp_path, capsys):
    suite, bundle = pair()
    data = tmp_path / "suite.json"
    data.write_text(suite.model_dump_json())
    sub = tmp_path / "predictions.json"
    sub.write_text(
        json.dumps(
            {"predictions": {k: v.model_dump() for k, v in bundle["predictions"].items()}}
        )
    )
    args = ["fidelity-audit", str(sub), "--suite", str(data), "--split", "development"]
    assert main([*args, "--wording"]) == 0
    rows = [WordingQuestion.model_validate(x) for x in json.loads(capsys.readouterr().out)]
    assert rows == wording_questions(suite, bundle, split="development")
    decision = rows[0].decision(
        equivalent=False, reviewer="R", reviewed_on="2026-12-29", reason="Sell reverses keep."
    )
    target = tmp_path / "review.json"
    target.write_text(Adjudications(decisions=[decision]).model_dump_json())
    assert main([*args, "--adjudications", str(target)]) == 0
    assert json.loads(capsys.readouterr().out)["reviewed_fidelity"] is not None
    with pytest.raises(SystemExit):
        main([*args, "--wording", "--adjudications", str(target)])
