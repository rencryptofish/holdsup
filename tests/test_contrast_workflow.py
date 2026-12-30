import json
from pathlib import Path

import pytest

from holdsup import predict_contrasts, resolve_contrasts
from holdsup.contrast_review import ContrastPacket, contrast_plan
from holdsup.contrast_workflow import ContrastRound, ContrastWorkflow, review_contrasts
from holdsup.models import Argument
from holdsup.reader import Completion

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "contrasts" / "workflow.json"


@pytest.fixture
def job():
    return json.loads(EXAMPLE.read_text())


@pytest.fixture
def panel(job):
    return job["panel"]


def ballot(packet, reviewer, after="yes", *, kind="human"):
    return {
        "revision": packet.revision,
        "reviewer": reviewer,
        "kind": kind,
        "answers": {
            key: {
                "before": {"support": "yes"},
                "after": {"support": after},
                "rationale": f"Private rationale from {reviewer}.",
            }
            for key in packet.questions
        },
    }


def test_live_review_refits_survivors_and_offline_replay_reproduces_decisions(panel):
    prompts = []

    def provider(role):
        def read(prompt):
            prompts.append(prompt)
            packet = ContrastPacket.from_json(prompt.rsplit("\n", 1)[1])
            (question,) = packet.questions.values()
            staffed = any("caretaker" in question.facts[f].quote for f in question.after)
            vote = ballot(packet, role, "yes" if staffed else "no", kind="model")
            return Completion(text=json.dumps(vote), output_tokens=12)

        return read

    result = review_contrasts(
        {"panel": panel}, provider("review_1"), second_reviewer=provider("review_2")
    )
    assert (result.status, result.stop, result.selected) == (
        "selected",
        "single_survivor",
        "reading_2",
    )
    first, second = result.rounds
    assert first.decision.remaining == second.plan.readers == ["reading_2", "reading_3"]
    assert first.plan.packet.questions.keys().isdisjoint(second.plan.packet.questions)
    assert len(prompts) == 4 and all(c.completion.output_tokens == 12 for c in result.calls)
    private = [
        "Private rationale",
        "predictions",
        result.comparison_revision,
        *panel["readings"],
    ]
    assert all(token not in prompt for prompt in prompts for token in private)
    assert all(next(iter(first.plan.packet.questions)) not in p for p in prompts[2:])

    replies = {c.task: c.completion.text for c in result.calls}
    replay = review_contrasts({"panel": panel, "responses": replies})
    assert replay.rounds == result.rounds and replay.selected == result.selected
    assert [c.prompt_sha256 for c in replay.calls] == [c.prompt_sha256 for c in result.calls]
    graph = ContrastWorkflow.from_json(replay.model_dump_json()).argument(panel)
    assert graph == Argument.model_validate(panel["readings"]["reading_2"])
    replay.rounds.pop(0)
    with pytest.raises(ValueError, match="history"):
        replay.argument(panel)


def test_selection_export_rejects_changed_panel_and_inconsistent_winner(job, panel):
    result = review_contrasts(job)
    assert result.selected == "reading_2"
    forged = result.model_copy(update={"selected": "reading_1"})
    with pytest.raises(ValueError):
        forged.argument(panel)
    altered = result.model_copy(deep=True)
    altered.rounds[0].decision.resolution.ballots[0].answers.clear()
    with pytest.raises(ValueError, match="replay"):
        altered.argument(panel)
    panel["readings"]["reading_1"]["steps"]["s1"]["premises"].remove("staff")
    with pytest.raises(ValueError, match="changed"):
        result.argument(panel)
    stale = review_contrasts(job)
    assert stale.status == "invalid" and stale.selected is None
    assert all("revision" in c.error for c in stale.calls)


def test_pending_and_budget_never_export_a_partial_choice(panel):
    pending = review_contrasts({"panel": panel})
    assert pending.status == "pending" and pending.stop == "waiting"
    assert set(pending.pending) == {"r1.review_1", "r1.review_2"}
    packet = pending.rounds[0].plan.packet
    replies = {"r1.review_1": ballot(packet, "Alice")}
    partial = review_contrasts({"panel": panel, "responses": replies})
    assert partial.rounds[0].decision is None
    assert partial.pending == {"r1.review_2": pending.pending["r1.review_2"]}
    replies["r1.review_2"] = ballot(packet, "Bob")
    limited = review_contrasts({"panel": panel, "responses": replies, "max_rounds": 1})
    assert (limited.status, limited.stop) == ("ambiguous", "budget")
    assert limited.remaining == ["reading_2", "reading_3"]
    for run in (pending, partial, limited):
        assert run.selected is None
        with pytest.raises(ValueError, match="no unique"):
            run.argument(panel)


def test_export_rejects_incomplete_review_even_with_one_remaining_reader(panel):
    panel["max_cases"] = 1
    result = review_contrasts({"panel": panel})
    assert result.stop == "incomplete_search"
    plan = contrast_plan(panel)
    prediction = predict_contrasts(plan.packet, panel["readings"]["reading_2"])
    votes = [
        {**ballot(plan.packet, name), "answers": prediction.answers} for name in ("A", "B")
    ]
    decision = resolve_contrasts(panel, plan, votes)
    assert decision.status == "unresolved" and decision.remaining == ["reading_2"]
    forged = result.model_copy(
        update={
            "complete": True,
            "partial": [],
            "status": "selected",
            "selected": "reading_2",
            "stop": "single_survivor",
            "remaining": decision.remaining,
            "rounds": [ContrastRound(plan=plan, decision=decision)],
        }
    )
    with pytest.raises(ValueError, match="history"):
        ContrastWorkflow.from_json(forged.model_dump_json()).argument(panel)


def test_adjudicator_sees_no_votes_and_can_answer_only_disputed_questions(panel):
    request = {"panel": panel, "questions_per_round": 2}
    packet = review_contrasts(request).rounds[0].plan.packet
    disputed, agreed = packet.questions
    red, blue = ballot(packet, "red", "no"), ballot(packet, "blue", "no")
    blue["answers"][disputed]["after"]["support"] = "yes"
    replies = {"r1.review_1": red, "r1.review_2": blue}
    request["responses"] = replies
    waiting = review_contrasts(request)
    assert set(waiting.pending) == {"r1.adjudicate"} and waiting.rounds[0].decision is None
    prompt = waiting.pending["r1.adjudicate"]
    assignment = prompt.split("\n", 1)[0]
    assert disputed in assignment and agreed not in assignment
    assert "Private rationale" not in prompt and "predictions" not in prompt

    judge = ballot(packet, "adjudicate", "no", kind="model")
    replies["r1.adjudicate"] = judge
    invalid = review_contrasts(request)
    assert invalid.status == "invalid" and "assigned" in invalid.calls[-1].error
    del judge["answers"][agreed]
    result = review_contrasts(request)
    resolution = result.rounds[0].decision.resolution
    assert resolution.agreed == [agreed]
    assert resolution.conflicts == resolution.adjudicated == [disputed]
    assert result.selected == "reading_1"
    del replies["r1.adjudicate"]
    live = review_contrasts(request, adjudicator=lambda prompt: json.dumps(judge))
    assert live.rounds == result.rounds and live.selected == result.selected


@pytest.mark.parametrize(
    ("first_label", "status"),
    [("abstain", "unresolved"), ("missing", "ambiguous"), ("cumulative", "ambiguous")],
)
def test_later_single_survivor_does_not_settle_an_earlier_gap(panel, first_label, status):
    plan = contrast_plan(panel, limit=1)
    replies = {f"r1.review_{i}": ballot(plan.packet, str(i), first_label) for i in (1, 2)}
    request = {"panel": panel, "responses": replies}
    next_packet = review_contrasts(request).rounds[1].plan.packet
    replies.update({f"r2.review_{i}": ballot(next_packet, str(i)) for i in (1, 2)})
    result = review_contrasts(request)
    assert result.rounds[1].decision.selected == "reading_3"
    assert result.remaining == ["reading_3"] and result.stop == "single_survivor"
    assert result.status == status and result.selected is None
    with pytest.raises(ValueError, match="no unique"):
        result.argument(panel)


def test_unassessed_reasons_on_the_last_survivor_still_block_selection(job):
    job["max_subsets"] = 1
    partial = review_contrasts(job)
    assert "reading_2" in partial.rounds[0].decision.skipped
    packet = partial.rounds[1].plan.packet
    job["responses"].update({f"r2.review_{i}": ballot(packet, str(i), "no") for i in (1, 2)})
    result = review_contrasts(job)
    assert result.remaining == ["reading_2"] and result.selected is None
    assert result.status == "unresolved"


def test_missing_answers_are_unresolved_and_contradictions_can_exclude_everyone(panel):
    plan = contrast_plan(panel)
    replies = {f"r1.review_{i}": ballot(plan.packet, str(i)) for i in (1, 2)}
    request = {"panel": panel, "responses": replies, "questions_per_round": 2}
    for vote in replies.values():
        for answer in vote["answers"].values():
            answer["before"]["support"] = "no"
    conflict = review_contrasts(request)
    assert (conflict.status, conflict.stop) == ("conflict", "no_survivors")
    assert not conflict.remaining and conflict.selected is None
    replies["r1.review_2"]["answers"] = {}
    result = review_contrasts(request)
    assert (result.status, result.stop) == ("unresolved", "exhausted")
    assert result.remaining == sorted(panel["readings"]) and not result.pending


def test_incomplete_search_and_identical_graphs_stop_without_review(panel):
    partial = review_contrasts({"panel": {**panel, "max_cases": 1}})
    assert partial.stop == "incomplete_search" and not partial.complete and partial.partial
    graph = panel["readings"]["reading_1"]
    identical = review_contrasts({"panel": {"readings": {"a": graph, "b": graph}}})
    assert identical.stop == "no_questions" and identical.complete
    for result in (partial, identical):
        assert result.status == "unresolved" and result.selected is None
        assert not result.calls and not result.pending and not result.rounds


@pytest.mark.parametrize("identity", [("review_1", "human"), ("other", "model")])
def test_live_models_must_use_assigned_identity_and_kind(panel, identity):
    def impersonate(prompt):
        packet = ContrastPacket.from_json(prompt.rsplit("\n", 1)[1])
        return json.dumps(ballot(packet, identity[0], kind=identity[1]))

    result = review_contrasts({"panel": panel}, impersonate)
    assert (result.status, result.stop) == ("invalid", "invalid_response")
    assert all("assigned reviewer" in c.error for c in result.calls)
    assert not result.selected and result.rounds[0].decision is None


def test_duplicate_reviewer_replay_is_invalid(job):
    replies = job["responses"]
    replies["r1.review_2"]["reviewer"] = "  " + replies["r1.review_1"]["reviewer"].upper()
    result = review_contrasts(job)
    assert result.status == "invalid" and result.selected is None
    assert "distinct" in result.calls[-1].error


def test_bad_callback_preserves_other_call_and_redacts_provider_exception(panel):
    def failed(prompt):
        raise RuntimeError("secret credential")

    result = review_contrasts({"panel": panel}, failed, second_reviewer=lambda prompt: "bad")
    assert result.status == "invalid" and len(result.calls) == 2
    assert result.calls[0].error == "RuntimeError" and "secret credential" not in str(result)
    assert result.calls[1].error and result.calls[1].completion.text == "bad"
    assert result.rounds[0].decision is None
