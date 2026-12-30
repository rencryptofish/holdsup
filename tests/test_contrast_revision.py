"""Whole-argument revisions with two independent votes and an unseen control."""

import json

import pytest

from holdsup import (
    Argument,
    ContrastBallot,
    ContrastInput,
    ContrastReviewInput,
    ContrastRevision,
    ContrastRevisionInput,
    EndpointAnswer,
    Step,
    contrast_plan,
    revise_contrasts,
)
from holdsup.reader import Completion


def reading(*premises):
    quotes = {
        "clean": "The hall is clean.",
        "staff": "The hall is staffed.",
        "lit": "The hall is lit.",
        "open": "Open the hall.",
        "test": "The hall passes the lighting test.",
    }
    return Argument.model_validate(
        {
            "source": {"text": " ".join(quotes.values())},
            "claims": {k: {"quote": v, "proposition": v} for k, v in quotes.items()},
            "thesis": "open",
            "steps": {
                "entry": {"premises": list(premises), "conclusion": "open"},
                "lamps": {"premises": ["lit"], "conclusion": "test"},
            },
        }
    )


def reviewed(panel, plan, answers):
    ballots = [
        ContrastBallot(
            revision=plan.packet.revision, reviewer=name, kind="human", answers=answers
        )
        for name in ("Voter One", "Voter Two")
    ]
    return ContrastReviewInput(request=panel, plan=plan, ballots=ballots)


@pytest.fixture
def trial():
    panel = ContrastInput(
        readings={"bravo": reading("staff", "lit"), "alpha": reading("clean", "staff")},
        both_directions=True,
    )
    plan = contrast_plan(panel, readers=["bravo", "alpha"])
    visible, control = sorted(
        plan.packet.questions, key=lambda k: plan.packet.questions[k].before is None
    )
    # Removing cleanliness leaves staff and light. Neither draft treats light alone
    # as sufficient. The reverse question grants only cleanliness and staff.
    answers = {
        visible: {
            "before": {"support": "yes"},
            "after": {"support": "yes", "reasons": [["f3"]]},
            "rationale": "Private feedback.",
        },
        control: {"after": {"support": "yes"}, "rationale": "Private control."},
    }
    review = reviewed(panel, plan, answers)
    return ContrastRevisionInput(review=review, holdout=[control]), visible, control


def submit(job, **changes):
    pending = revise_contrasts(job)
    assert pending.status == "pending"
    reply = {"revision": pending.revision, "rationale": "The light suffices.", **changes}
    return revise_contrasts({**job.model_dump(), "responses": {"revise": reply}})


def test_held_out_votes_never_break_a_tie_or_change_the_editor_prompt(trial):
    job, visible, control = trial
    first = revise_contrasts(job)
    for ballot in job.review.ballots:
        ballot.answers[control].after.support = "no"
        ballot.answers[visible].rationale = "Different private prose."
    second = revise_contrasts(job)
    assert first.base == second.base == "alpha"
    assert first.feedback == second.feedback == [visible]
    assert first.before[control] == "match" and second.before[control] == "different"
    assert first.review_revision != second.review_revision
    assert first.revision == second.revision and first.pending == second.pending
    prompt = first.pending["revise"]
    body = json.loads(prompt.rsplit("\n", 1)[1])
    (check,) = body["checks"]
    assert check["codes"]["f3"] == "lit"
    assert check["grants"]["after"] == ["f2", "f3"]
    assert check["expected"]["after"] == {"support": "yes", "reasons": [["f3"]]}
    assert body["editable"] == ["open"]
    for token in (
        "Private",
        "Voter",
        "predictions",
        "alpha",
        "bravo",
        control,
        job.review.plan.revision,
        first.review_revision,
    ):
        assert token not in prompt
    # With both labels visible the reverse judgment really would favor bravo.
    job.holdout.clear()
    assert revise_contrasts(job).base == "bravo"


def test_live_edit_and_saved_replay_preserve_the_whole_draft_and_review(trial):
    job, visible, control = trial
    original = job.model_dump_json()

    def editor(prompt):
        task = json.loads(prompt.rsplit("\n", 1)[1])
        patch = {
            "revision": task["revision"],
            "steps": {"alternative": {"premises": ["lit"], "conclusion": "open"}},
            "rationale": "The light provides a separate reason.",
        }
        return Completion(text=json.dumps(patch), output_tokens=20)

    result = revise_contrasts(job, editor)
    assert result.status == "compatible"
    assert result.before == {visible: "different", control: "match"}
    assert result.after == {visible: "match", control: "match"}
    assert job.model_dump_json() == original
    draft = job.review.request.readings[result.base]
    candidate = result.candidate
    assert candidate.source == draft.source and candidate.claims == draft.claims
    assert candidate.thesis == draft.thesis and candidate.objections == draft.objections
    assert candidate.steps == {**draft.steps, **result.patch.steps}
    assert ContrastRevision.from_json(result.model_dump_json()) == result

    (call,) = result.calls
    assert call.task == "revise" and call.completion.output_tokens == 20
    saved = ContrastRevisionInput.from_json(original)
    saved.responses[call.task] = call.completion.text
    replay = revise_contrasts(saved, lambda _: pytest.fail("saved reply should take priority"))
    assert replay.calls[0].prompt_sha256 == call.prompt_sha256
    assert replay.model_dump(exclude={"calls"}) == result.model_dump(exclude={"calls"})
    saved.review.request.readings["bravo"].steps["entry"].premises = ["lit"]
    with pytest.raises(ValueError, match="different comparison"):
        revise_contrasts(saved)


def test_fixing_visible_feedback_can_break_a_previously_matching_control(trial):
    job, visible, control = trial
    result = submit(job, steps={"entry": {"premises": ["lit"], "conclusion": "open"}})
    assert result.status == "regression" and result.candidate is not None
    assert result.before == {visible: "different", control: "match"}
    assert result.after == {visible: "match", control: "different"}


def test_a_grant_used_only_in_the_control_is_scored_after_the_edit(trial):
    job, control, visible = trial
    # Reverse the split. Only the hidden question grants light. Making light
    # derivable from staffing is a legal edit that breaks replay of the control.
    job.holdout = [control]
    job.base = "bravo"
    for vote in job.review.ballots:
        vote.answers[visible].after.reasons = [["f2"]]
        vote.answers[control].after.reasons = [["f2", "f3"]]
    result = submit(job, steps={"lights_on": {"premises": ["staff"], "conclusion": "lit"}})
    assert result.status == "regression" and result.candidate is not None
    assert result.before == {visible: "different", control: "match"}
    assert result.after == {visible: "match", control: "unknown"}


def test_support_alone_cannot_resolve_a_disagreement_about_reasons(trial):
    job, visible, control = trial
    result = submit(job, steps={"entry": {"premises": ["staff"], "conclusion": "open"}})
    assert result.status == "conflict" and result.candidate is not None
    assert result.after == {visible: "different", control: "match"}
    job.review.max_subsets = 1
    unknown = submit(job, steps={"alternative": {"premises": ["lit"], "conclusion": "open"}})
    assert unknown.status == "conflict" and unknown.after[visible] == "unknown"


def test_last_step_feedback_can_restore_a_skipped_intermediate_but_never_grant_it():
    shortcut = reading("lit")
    del shortcut.steps["lamps"]
    via = reading("test")
    other = shortcut.model_copy(deep=True)
    other.claims["test"].speaker = "Another speaker"
    panel = ContrastInput(readings={"shortcut": shortcut, "via": via, "other": other})
    plan = contrast_plan(panel)
    ticket = next(k for k, q in plan.packet.questions.items() if q.intermediates)
    answer = {
        "after": {"support": "yes", "reasons": [["f1"]], "direct": [{"premises": ["i1"]}]},
        "rationale": "Passing the test is the direct reason to open.",
    }
    review = reviewed(panel, plan, {ticket: answer})
    unaligned = revise_contrasts(ContrastRevisionInput(review=review, base="other"))
    assert unaligned.status == "unaligned" and unaligned.base is None
    assert not unaligned.pending and not unaligned.calls

    job = ContrastRevisionInput(review=review, base="shortcut")
    pending = revise_contrasts(job)
    assert pending.base == "shortcut" and pending.before[ticket] == "different"
    body = json.loads(pending.pending["revise"].rsplit("\n", 1)[1])
    (check,) = body["checks"]
    assert check["codes"] == {"f1": "lit", "i1": "test"}
    assert check["grants"] == {"after": ["f1"]}
    assert check["expected"]["after"]["direct"] == [{"premises": ["i1"]}]
    assert set(body["editable"]) == {"test", "open"}

    steps = {k: step.model_dump() for k, step in via.steps.items()}
    incomplete = submit(job, steps={"entry": steps["entry"]})
    assert incomplete.status == "conflict" and incomplete.after[ticket] == "different"
    restored = submit(job, steps=steps)
    assert restored.status == "compatible" and restored.after[ticket] == "match"
    assert restored.candidate == via


def test_unchanged_when_editor_abstains_or_visible_feedback_already_matches(trial):
    job, visible, control = trial
    kept = submit(job)
    assert kept.status == "unchanged" and kept.before == kept.after
    assert kept.patch is not None and kept.candidate is None
    for vote in job.review.ballots:
        vote.answers[visible].after = EndpointAnswer(support="no", reasons=[])
        vote.answers[control].after.support = "no"
    result = revise_contrasts(job)
    assert result.status == "unchanged" and result.base == "alpha"
    assert result.before == result.after == {visible: "match", control: "different"}
    assert not result.calls and not result.pending and result.candidate is None


@pytest.mark.parametrize("case", ["single", "dispute", "all_hidden", "ambiguous", "missing"])
def test_no_editor_without_definite_independent_visible_feedback(trial, case):
    job, visible, _ = trial
    if case == "single":
        job.review.ballots.pop()
    elif case == "dispute":
        job.review.ballots[0].answers[visible].after = EndpointAnswer(support="no")
    elif case == "all_hidden":
        job.holdout.append(visible)
    else:
        for vote in job.review.ballots:
            vote.answers[visible].after = EndpointAnswer(support=case)
    result = revise_contrasts(job, lambda _: pytest.fail("no editor expected"))
    assert result.status == "no_feedback" and result.base is None
    assert not result.feedback and not result.calls and not result.pending
    assert result.patch is result.candidate is None


def test_partial_search_has_feedback_but_never_asks_an_editor(trial):
    job, _, _ = trial
    panel = job.review.request
    panel.targets = {"alpha": ["open", "staff"]}
    plan = contrast_plan(panel)
    assert plan.partial and plan.packet.questions
    answers = {
        k: {
            "before": {"support": "yes"} if q.before is not None else None,
            "after": {"support": "no"},
            "rationale": "The hall needs both staff and light.",
        }
        for k, q in plan.packet.questions.items()
    }
    review = reviewed(panel, plan, answers)
    result = revise_contrasts({"review": review}, lambda _: pytest.fail("no edit"))
    assert result.status == "incomplete_search" and result.feedback
    assert result.base is None and not result.calls and not result.pending


def test_reviewer_independence_and_endpoint_grants_are_checked_before_editing(trial):
    job, visible, _ = trial
    second = job.review.ballots[1]
    second.reviewer = "  VOTER   ONE "
    with pytest.raises(ValueError, match="distinct"):
        revise_contrasts(job)
    second.reviewer = "Other"
    second.answers[visible].after.reasons = [["f1"]]
    with pytest.raises(ValueError, match="unavailable facts"):
        revise_contrasts(job)


def test_base_and_distinct_controls_must_belong_to_the_reviewed_panel(trial):
    job, _, control = trial
    with pytest.raises(ValueError, match="base"):
        revise_contrasts({**job.model_dump(), "base": "unknown"})
    for holdout in ([control, control], ["unknown"]):
        with pytest.raises(ValueError, match="holdout"):
            revise_contrasts({**job.model_dump(), "holdout": holdout})


def test_only_an_independent_ruling_can_supply_disputed_feedback(trial):
    job, visible, control = trial
    first, second = job.review.ballots
    second.answers[visible].after = EndpointAnswer(support="no")
    judge = job.review.adjudicator = first.model_copy(deep=True)
    del judge.answers[control]
    with pytest.raises(ValueError, match="distinct"):
        revise_contrasts(job)
    judge.reviewer = "Third voter"
    del second.answers[control]
    result = submit(
        job,
        steps={"alternative": {"premises": ["lit"], "conclusion": "open"}},
        objections={"exception": {"by": "clean", "kind": "undercut", "target": "alternative"}},
    )
    assert result.feedback == [visible] and result.status == "compatible"
    assert result.after == {visible: "match", control: "open"}
    assert result.candidate.objections["exception"].target == "alternative"


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"revision": "stale"}, id="stale"),
        pytest.param({"thesis": "test"}, id="fixed-thesis"),
        pytest.param({"remove_steps": ["ghost"]}, id="unknown-step"),
        pytest.param({"remove_steps": ["lamps"]}, id="unrelated-removal"),
        pytest.param({"remove_steps": ["entry"]}, id="no-target-derivation"),
        pytest.param(
            {"steps": {"new": {"premises": ["clean"], "conclusion": "test"}}},
            id="unrelated-conclusion",
        ),
        pytest.param(
            {"objections": {"new": {"by": "clean", "kind": "undercut", "target": "lamps"}}},
            id="unrelated-objection",
        ),
        pytest.param(
            {"steps": {"new": {"premises": ["lit"], "conclusion": "clean"}}},
            id="derived-granted-fact",
        ),
        pytest.param(
            {"steps": {"entry": {"premises": ["open"], "conclusion": "open"}}},
            id="cycle",
        ),
        pytest.param(
            {
                "steps": {
                    "entry": {"premises": ["lit"], "conclusion": "open", "force": "necessary"}
                }
            },
            id="necessary-step",
        ),
        pytest.param(
            {
                "remove_steps": ["entry"],
                "steps": {"new": {"premises": ["lit"], "conclusion": "open"}},
            },
            id="combined-edit-limit",
        ),
    ],
)
def test_invalid_patch_has_no_partial_candidate_or_new_scores(trial, change):
    job, _, _ = trial
    job.max_edits = 1
    result = submit(job, **change)
    assert result.status == "invalid" and result.calls[0].error
    assert result.patch is result.candidate is None
    assert result.before and not result.after and not result.pending


@pytest.mark.parametrize(
    "change",
    [
        {"remove_steps": ["protected"]},
        {"steps": {"protected": {"premises": ["lit"], "conclusion": "open"}}},
    ],
    ids=["delete", "downgrade"],
)
def test_existing_necessary_step_cannot_be_deleted_or_made_defeasible(change):
    draft = reading("clean", "staff")
    draft.steps["protected"] = Step(premises=["lit"], conclusion="open", force="necessary")
    panel = ContrastInput(readings={"alpha": draft, "bravo": reading("staff", "lit")})
    plan = contrast_plan(panel)
    (ticket,) = plan.packet.questions
    answer = {
        "before": {"support": "yes"},
        "after": {"support": "yes", "reasons": [["f3"]]},
        "rationale": "The light provides a sufficient reason.",
    }
    review = reviewed(panel, plan, {ticket: answer})
    result = submit(ContrastRevisionInput(review=review, base="alpha"), **change)
    assert result.status == "invalid" and result.calls[0].error
    assert result.candidate is None
