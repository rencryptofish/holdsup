"""A blind choice alone must not authorize a change of reasoning path."""

import pytest

from holdsup import (
    Argument,
    ContrastBallot,
    ContrastInput,
    ContrastReviewInput,
    PathGuardInput,
    contrast_plan,
    guard_paths,
    predict_contrasts,
)


def reading(
    *, via, route=("safe",), thesis="open", block=False, omit_staff=False, visibility="lit"
):
    text = {
        "lit": "The lights work.",
        "clear": "The path is visible.",
        "safe": "The site is safe.",
        "staff": "A technician is present.",
        "open": "The event can proceed.",
    }
    steps = {
        "safety": {"premises": ["clear" if via else "lit"], "conclusion": "safe"},
        "event": {"premises": list(route), "conclusion": "open"},
    }
    if visibility is not None:
        steps["visibility"] = {"premises": [visibility], "conclusion": "clear"}
    return Argument.model_validate(
        {
            "source": {"text": " ".join(text.values())},
            "claims": {
                key: {"quote": value, "proposition": value}
                for key, value in text.items()
                if not (omit_staff and key == "staff")
            },
            "thesis": thesis,
            "steps": steps,
            "objections": {"stop": {"kind": "undercut", "by": "lit", "target": "event"}}
            if block
            else {},
        }
    )


def job(old=None, new=None, *, target="safe", max_cases=512):
    readings = {"original": old or reading(via=False), "revision": new or reading(via=True)}
    panel = ContrastInput(
        readings=readings, targets={"original": [target]}, max_cases=max_cases
    )
    plan = contrast_plan(panel)
    # Synthetic votes for the second graph isolate the guard from reviewer quality.
    prediction = predict_contrasts(plan.packet, readings["revision"])
    assert len(prediction.answers) == 1 and not prediction.unanswered
    review = ContrastReviewInput(
        request=panel,
        plan=plan,
        ballots=[
            ContrastBallot(
                reviewer=name,
                revision=plan.packet.revision,
                kind="model",
                answers=prediction.answers,
            )
            for name in ("first", "second")
        ],
    )
    return PathGuardInput(review=review, baseline="original")


def test_same_roots_allows_new_inference_on_the_thesis_path_and_checks_other_targets():
    data = job()
    result = guard_paths(data.model_dump())
    assert result.scope == "same_roots"
    assert result.changed and result.reading == "revision" and not result.issues
    assert result.direct_questions == list(data.review.plan.packet.questions)
    report = result.comparison
    assert report.complete and not report.pairs[0].role_changes
    assert {report.claims[c.target].ids["original"] for c in report.cases} == {
        "clear",
        "safe",
        "open",
    }
    assert all(c.status == "no_acceptance_difference" for c in report.cases)


def test_shared_roots_requires_explicit_opt_in_and_records_lost_root():
    data = job(old=reading(via=False, visibility=None))
    strict = guard_paths(data)
    assert strict.decision.selected == "revision" and not strict.changed
    assert strict.reading == "original" and "starting fact changed" in strict.issues[0]
    data.scope = "shared_roots"
    shared = guard_paths(data)
    assert shared.changed and not shared.issues and shared.reading == "revision"
    report = shared.comparison
    (changed,) = report.pairs[0].role_changes
    assert report.claims[changed].ids["original"] == "clear"
    assert changed not in report.pairs[0].roots


def test_the_reviewed_target_can_be_the_thesis_itself():
    result = guard_paths(
        job(old=reading(via=False, thesis="safe"), new=reading(via=True, thesis="safe"))
    )
    assert result.changed and result.reading == "revision"
    assert result.direct_questions and not result.issues


@pytest.mark.parametrize(
    "old_connected,new_connected", [(False, False), (False, True), (True, False)]
)
def test_direct_change_must_be_on_the_thesis_path_in_both_graphs(old_connected, new_connected):
    def route(connected):
        return ("safe",) if connected else ("lit",)

    result = guard_paths(
        job(
            reading(via=False, route=route(old_connected)),
            reading(via=True, route=route(new_connected)),
        )
    )
    assert result.decision.selected == "revision" and result.direct_questions
    assert result.reading == "original" and not result.changed
    assert result.issues == ["The reviewed change is outside the reasoning for the thesis."]


@pytest.mark.parametrize("scope", ["same_roots", "shared_roots"])
@pytest.mark.parametrize("blocked", [False, True])
def test_hidden_acceptance_difference_blocks_even_a_reviewed_route(scope, blocked):
    data = job(
        new=reading(via=True, route=("safe",) if blocked else ("safe", "staff"), block=blocked)
    )
    data.scope = scope
    result = guard_paths(data)
    assert result.decision.selected == "revision" and not result.changed
    assert result.reading == "original" and "Equal acceptance" in result.issues[0]
    report = result.comparison
    (dispute,) = [c for c in report.cases if report.claims[c.target].ids["original"] == "open"]
    assert dispute.witness is not None
    assert dispute.status == ("no_joint_support" if blocked else "single_withdrawal")


def test_different_intermediate_acceptance_blocks_a_switch_despite_equivalent_theses():
    result = guard_paths(job(old=reading(via=False, visibility="staff")))
    assert result.decision.selected == "revision" and not result.changed
    report = result.comparison
    assert {report.claims[c.target].ids["original"]: c.status for c in report.cases} == {
        "clear": "single_withdrawal",
        "safe": "no_acceptance_difference",
        "open": "no_acceptance_difference",
    }
    assert result.reading == "original" and "Equal acceptance" in result.issues[0]


def test_no_joint_support_without_counterexample_preserves_equal_acceptance():
    data = job(old=reading(via=False, block=True), new=reading(via=True, block=True))
    result = guard_paths(data)
    assert result.changed and not result.issues
    assert any(
        c.status == "no_joint_support" and c.witness is None for c in result.comparison.cases
    )


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"new": reading(via=True, thesis="safe")}, "same aligned, derived thesis"),
        ({"new": reading(via=True, omit_staff=True)}, "cannot be compared reliably"),
        ({"max_cases": 1}, "comparison did not finish"),
    ],
)
def test_incompatible_or_incomplete_comparison_is_not_permission_to_switch(options, message):
    result = guard_paths(job(**options))
    assert result.decision.selected == "revision" and result.direct_questions
    assert result.reading == "original" and not result.changed
    assert any(message in issue for issue in result.issues)


def test_a_verdict_difference_without_a_reviewed_step_is_insufficient():
    data = job(new=reading(via=True, route=("safe", "staff")), target="open")
    result = guard_paths(data)
    assert result.decision.selected == "revision" and not result.changed
    assert result.reading == "original" and not result.direct_questions
    assert result.comparison is None and "No reviewed final inference" in result.issues[0]


def test_direct_choice_without_minimal_reasons_cannot_switch():
    data = job()
    for vote in data.review.ballots:
        next(iter(vote.answers.values())).after.reasons = None
    result = guard_paths(data)
    assert result.decision.selected == "revision" and not result.changed
    assert not result.direct_questions and result.issues


def test_unresolved_and_already_selected_baseline_have_distinct_outcomes():
    data = job()
    data.baseline = "revision"
    selected = guard_paths(data)
    assert not selected.issues and not selected.changed and selected.reading == "revision"
    assert selected.comparison is None
    data.review.ballots.pop()
    undecided = guard_paths(data)
    assert undecided.decision.status == "unresolved"
    assert undecided.issues and not undecided.changed and undecided.reading == "revision"
    assert undecided.comparison is None
    with pytest.raises(ValueError, match="baseline"):
        guard_paths({**data.model_dump(), "baseline": "unreviewed"})
