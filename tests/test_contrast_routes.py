"""The same starting facts can support different final inferences."""

import pytest

from holdsup import (
    Argument,
    ContrastBallot,
    ContrastInput,
    ContrastSession,
    EndpointAnswer,
    contrast_plan,
    contrast_prompt,
    predict_contrasts,
    reconcile_ballots,
    resolve_contrasts,
    validate_ballot,
)


def graph(moves, objections=None):
    claims = {
        "x": "The lights work.",
        "y": "A technician is present.",
        "z": "The path is clear.",
        "i": "The site is safe.",
        "t": "The event can proceed.",
    }
    return Argument.model_validate(
        {
            "source": {"text": " ".join(claims.values())},
            "claims": {k: {"quote": v, "proposition": v} for k, v in claims.items()},
            "thesis": "t",
            "steps": {k: {"premises": list(p), "conclusion": c} for k, (p, c) in moves.items()},
            "objections": objections or {},
        }
    )


def answers(plan, graph):
    reply = predict_contrasts(plan.packet, graph)
    assert not reply.unanswered
    return [
        ContrastBallot(
            revision=plan.packet.revision, reviewer=name, kind="model", answers=reply.answers
        )
        for name in ("first", "second")
    ]


def shortcut():
    direct = graph({"step": ("x", "t")})
    via = graph({"path": ("x", "i"), "last": ("i", "t")})
    return ContrastInput(readings={"shortcut": direct, "full": via})


def test_asking_about_final_inference_separates_same_root_shortcut():
    panel = shortcut()
    plan = contrast_plan(panel)
    assert len(plan.packet.questions) == 1
    ticket, q = next(iter(plan.packet.questions.items()))
    assert q.after == ["f1"] and q.intermediates["i1"].quote == "The site is safe."
    assert "intermediates" in contrast_prompt(plan.packet)
    assert "shortcut" not in contrast_prompt(plan.packet)
    for selected in panel.readings:
        votes = answers(plan, panel.readings[selected])
        assert votes[0].answers[ticket].after.reasons == [["f1"]]
        assert votes[0].answers[ticket].after.direct[0].premises == (
            ["i1"] if selected == "full" else ["f1"]
        )
        assert resolve_contrasts(panel, plan, votes).selected == selected
        for vote in votes:
            vote.answers[ticket].after.direct = None
        assert resolve_contrasts(panel, plan, votes).status == "ambiguous"


def test_direct_dispute_requires_independent_adjudication():
    panel = shortcut()
    plan = contrast_plan(panel)
    left = answers(plan, panel.readings["full"])
    right = answers(plan, panel.readings["shortcut"])
    assert reconcile_ballots(plan.packet, [left[0], right[1]]).conflicts == list(
        plan.packet.questions
    )
    assert resolve_contrasts(panel, plan, [left[0], right[1]]).status == "unresolved"
    third = left[0].model_copy(update={"reviewer": "third"})
    assert (
        resolve_contrasts(panel, plan, [left[0], right[1]], adjudicator=third).selected
        == "full"
    )


def test_intermediate_cannot_be_granted_or_invented_as_a_reason():
    p = shortcut()
    plan = contrast_plan(p)
    key = next(iter(plan.packet.questions))
    vote = answers(plan, p.readings["full"])[0]
    vote.answers[key].after.reasons = [["i1"]]
    with pytest.raises(ValueError, match="unavailable facts"):
        validate_ballot(plan.packet, vote)
    vote.answers[key].after.reasons = [["f1"]]
    vote.answers[key].after.direct[0].premises = ["private"]
    with pytest.raises(ValueError, match="unavailable statements"):
        validate_ballot(plan.packet, vote)
    with pytest.raises(ValueError, match="single endpoint"):
        type(plan.packet.questions[key]).model_validate(
            {**plan.packet.questions[key].model_dump(), "before": ["f1"]}
        )


def test_last_inference_preserves_backing_and_joint_premises():
    left = graph({"s": ("xy", "t")})
    right = graph({"s": ("x", "t")})
    right.steps["s"].backing = ["y"]
    p = ContrastInput(readings={"joint": left, "backed": right})
    plan = contrast_plan(p)
    assert len(plan.packet.questions) == 1
    assert next(iter(plan.packet.questions.values())).intermediates == {}
    votes = answers(plan, right)
    assert next(iter(votes[0].answers.values())).after.direct[0].backing == ["f2"]
    assert resolve_contrasts(p, plan, votes).selected == "backed"


@pytest.mark.parametrize(
    "direct",
    [
        [],
        [{"premises": []}],
        [{"premises": ["f1", "f1"]}],
        [{"premises": ["f1"], "backing": ["f1"]}],
        [{"premises": ["a", "b"]}, {"premises": ["b", "a"]}],
    ],
)
def test_direct_requires_valid_distinct_inference_groups(direct):
    with pytest.raises(ValueError):
        EndpointAnswer.model_validate({"support": "yes", "direct": direct})
    with pytest.raises(ValueError):
        EndpointAnswer.model_validate({"support": "no", "direct": [{"premises": ["a"]}]})


def test_opposite_context_becomes_a_distinct_review_question():
    a = graph({"sx": ("x", "t")}, {"response": {"by": "y", "target": "sx", "kind": "undercut"}})
    b = graph({"sxz": ("xz", "t"), "sy": ("y", "t")})
    data = ContrastInput(readings={"a": a, "b": b}, both_directions=True)
    session = ContrastSession(data)
    report = session.compare()
    plan = contrast_plan(session, report)
    assert plan.candidate_count == 2
    assert len({predictions["a"].after for predictions in plan.predictions.values()}) == 2
    assert sorted(q.before is None for q in plan.packet.questions.values()) == [False, True]
    assert resolve_contrasts(session, plan, answers(plan, a)).selected == "a"
    # A pair of individually reasonable judgments can contradict both hypotheses.
    votes = answers(plan, a)
    other = answers(plan, b)
    ticket = next(k for k, q in plan.packet.questions.items() if q.before is None)
    for left, right in zip(votes, other, strict=True):
        left.answers[ticket] = right.answers[ticket]
    assert resolve_contrasts(session, plan, votes).status == "conflict"
    report.cases[0].reverse.after = report.cases[0].witness.after
    with pytest.raises(ValueError, match="reverse witness"):
        contrast_plan(session, report)
