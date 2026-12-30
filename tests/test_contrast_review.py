"""End-to-end blind reviews over fictional source readings, with no model calls."""

import pytest
from pydantic import ValidationError

from holdsup.contrast import ContrastInput, ContrastReport, ContrastSession
from holdsup.contrast_review import (
    BlindClaim,
    BlindClaimIndex,
    BlindQuestion,
    ContrastBallot,
    ContrastDecision,
    ContrastPacket,
    ContrastPlan,
    ContrastResolution,
    ContrastReviewInput,
    EndpointAnswer,
    _stamp,
    contrast_plan,
    contrast_prompt,
    make_packet,
    match_blind_claim,
    minimal_reasons,
    reconcile_ballots,
    resolve_contrasts,
    validate_ballot,
)
from holdsup.models import Argument, Source

QUOTES = {
    "x": "We have a permit.",
    "y": "The work is done.",
    "z": "A path is clear.",
    "i": "The site is ready.",
    "t": "We can open.",
}
SOURCE = Source(text=" ".join(QUOTES.values()))


def graph(prefix, *groups):
    return Argument.model_validate(
        {
            "source": SOURCE,
            "thesis": prefix + "t",
            "claims": {prefix + k: {"quote": q, "proposition": q} for k, q in QUOTES.items()},
            "steps": {
                prefix + "step" + str(i): {
                    "premises": [prefix + k for k in group],
                    "conclusion": prefix + "t",
                }
                for i, group in enumerate(groups)
            },
        }
    )


def example(*, twin=False, max_cases=512):
    readings = {
        "alpha": graph("one_", "xyz"),
        "bravo": graph("two_", "xz", "yz"),
        "charlie": graph("three_", "xy", "xz"),
    }
    if twin:
        readings["delta"] = graph("four_", "xyz")
    return ContrastInput(readings=readings, max_cases=max_cases)


def public_claim(key):
    quote = QUOTES[key]
    start = SOURCE.text.index(quote)
    return BlindClaim(start=start, end=start + len(quote), quote=quote, proposition=quote)


def independent_packet():
    q = BlindQuestion(
        target=public_claim("t"),
        facts={key: public_claim(key) for key in "xyz"},
        before=list("xyz"),
        after=["y"],
    )
    return make_packet(SOURCE, {"drop": q, "control": q.model_copy(update={"before": None})})


def ballot(packet, reviewer, answers, *, kind="human"):
    return ContrastBallot(
        revision=packet.revision, reviewer=reviewer, kind=kind, answers=answers
    )


def votes(plan, answers):
    return [ballot(plan.packet, r, answers) for r in ["red", "blue"]]


def predicted(plan, reader):
    return {
        key: {
            "before": {"support": p[reader].before} if p[reader].before else None,
            "after": {"support": p[reader].after},
            "rationale": "Interpretation of the permit condition.",
        }
        for key, p in plan.predictions.items()
    }


def test_public_packet_round_trips_without_candidate_ids_or_predictions():
    job = example()
    original = job.model_dump_json()
    session = ContrastSession(job)
    private = contrast_plan(session)
    assert private == ContrastPlan.from_json(private.model_dump_json())
    assert private == contrast_plan(job.model_dump())
    prompt = contrast_prompt(private.packet)
    assert prompt == contrast_prompt(private.packet.model_dump())
    assert ContrastPacket.from_json(prompt.split("\n")[-1]) == private.packet
    for token in (
        "alpha",
        "bravo",
        "charlie",
        "one_",
        "two_",
        "three_",
        "readers",
        "predictions",
        "outcomes",
        "single_withdrawal",
        session.revision,
        private.revision,
        *session.claims,
    ):
        assert token not in prompt
    assert SOURCE.text in prompt
    assert "abstain" in prompt and "cumulative" in prompt and "missing" in prompt
    assert job.model_dump_json() == original
    with pytest.raises(ValueError):
        contrast_prompt(private.model_dump())


def test_packet_authorship_is_bound_to_exact_source_occurrence_and_metadata():
    packet = independent_packet()
    fresh = make_packet(SOURCE, packet.questions)
    assert packet == fresh
    assert (
        make_packet(Source(text=SOURCE.text + " "), packet.questions).revision
        != packet.revision
    )
    edited = packet.model_copy(deep=True)
    edited.questions["drop"].target.speaker = "Another speaker"
    with pytest.raises(ValueError, match="packet revision"):
        contrast_prompt(edited)
    edited = packet.model_copy(deep=True)
    edited.questions["drop"].target.quote = "W" * len(QUOTES["t"])
    with pytest.raises(ValueError, match="quote does not match"):
        make_packet(SOURCE, edited.questions)
    with pytest.raises(ValueError, match="distinct occurrences"):
        BlindQuestion(target=public_claim("x"), facts={"x": public_claim("x")}, after=["x"])
    with pytest.raises(ValueError, match="distinct available facts"):
        BlindQuestion(target=public_claim("t"), facts={}, after=["unavailable"])


@pytest.mark.parametrize(
    "reasons", [[], [[]], [["x", "x"]], [["x"], ["x", "y"]], [["x"], ["x"]]]
)
def test_sufficient_sets_are_a_nonempty_antichain_or_unknown(reasons):
    with pytest.raises(ValidationError):
        EndpointAnswer(support="yes", reasons=reasons)
    assert EndpointAnswer(support="yes").reasons is None
    with pytest.raises(ValueError, match="only a supported endpoint"):
        EndpointAnswer(support="no", reasons=[["y"]])


def test_ballot_checks_revision_endpoints_held_out_facts_and_unknown_fields():
    packet = independent_packet()
    answer = {
        "after": {"support": "yes", "reasons": [["y"]]},
        "rationale": "The work suffices.",
    }
    submitted = ballot(packet, "solo", {"control": answer})
    assert (
        validate_ballot(packet, ContrastBallot.from_json(submitted.model_dump_json()))
        == submitted
    )
    submitted.revision = "wrong"
    with pytest.raises(ValueError, match="different packet"):
        validate_ballot(packet, submitted)
    with pytest.raises(ValueError, match="unknown question"):
        validate_ballot(packet, ballot(packet, "solo", {"invented": answer}))
    with pytest.raises(ValueError, match="exact endpoints"):
        validate_ballot(packet, ballot(packet, "solo", {"drop": answer}))
    answer["after"]["reasons"] = [["x"]]
    with pytest.raises(ValueError, match="unavailable facts"):
        validate_ballot(packet, ballot(packet, "solo", {"control": answer}))
    with pytest.raises(ValidationError):
        validate_ballot(packet, {**submitted.model_dump(), "evidence": {"x": True}})


def test_two_independent_votes_reconciled_with_provenance_and_scoped_adjudication():
    packet = independent_packet()
    a = {
        "drop": {
            "before": {"support": "yes", "reasons": [["x"], ["z", "y"]]},
            "after": {"support": "no"},
            "rationale": "The author presents a second route.",
        },
        "control": {"after": {"support": "yes"}, "rationale": "Read as cumulative."},
    }
    first = ballot(packet, "First reader", a)
    a["drop"]["before"]["reasons"] = [["y", "z"], ["x"]]
    a["drop"]["rationale"] = "Alternative, independent basis."
    a["control"]["after"]["support"] = "no"
    second = ballot(packet, "second", a, kind="model")
    both = [first, second]
    assert reconcile_ballots(packet, [first]).unresolved == ["control", "drop"]
    initial = reconcile_ballots(packet, both)
    assert initial.agreed == ["drop"]
    assert initial.conflicts == initial.unresolved == ["control"]
    assert initial.ballots[1].kind == "model"
    assert initial.ballots[0].answers["drop"].rationale != a["drop"]["rationale"]
    with pytest.raises(ValueError, match="distinct"):
        reconcile_ballots(packet, [first, ballot(packet, " FIRST   Reader", a)])
    with pytest.raises(ValueError, match="independent ballots"):
        reconcile_ballots(packet, [first, second, first])
    with pytest.raises(ValueError, match="only conflicting"):
        reconcile_ballots(packet, both, adjudicator=ballot(packet, "third", a))
    judge = ballot(packet, "third", {"control": a["control"]})
    with pytest.raises(ValueError, match="distinct"):
        reconcile_ballots(
            packet, both, adjudicator=judge.model_copy(update={"reviewer": "SECOND"})
        )
    final = reconcile_ballots(packet, both, adjudicator=judge)
    assert final.adjudicated == ["control"] and final.conflicts == ["control"]
    assert not final.unresolved
    assert final.adjudicator == judge and final.answers["control"].after.support == "no"
    assert final.revision != initial.revision
    assert ContrastResolution.from_json(final.model_dump_json()) == final


def test_abstained_or_missing_votes_never_become_agreement():
    packet = independent_packet()
    answer = {"control": {"after": {"support": "abstain"}, "rationale": "No clear threshold."}}
    votes = [ballot(packet, k, answer) for k in ("one", "two")]
    outcome = reconcile_ballots(packet, votes)
    assert outcome.unresolved == ["control", "drop"]
    assert not outcome.conflicts and not outcome.answers
    with pytest.raises(ValueError, match="only conflicting"):
        reconcile_ballots(packet, votes, adjudicator=ballot(packet, "three", answer))


def test_minimal_sufficient_groups_and_exact_matching_on_fresh_graph():
    session = ContrastSession.single("candidate", graph("g_", "xz", "yz", "xyz"))
    index = BlindClaimIndex(session)
    target = index.match("candidate", public_claim("t"))
    facts = {k: index.match("candidate", public_claim(k)) for k in "xyz"}
    assert target == match_blind_claim(session, "candidate", public_claim("t"))
    assert all(facts.values())
    for update in [
        {"speaker": "another speaker"},
        {"qualifier": "possibly"},
        {"proposition": "We can open now."},
        {"depends_on": ["permit"]},
    ]:
        edited = public_claim("t").model_copy(update=update)
        assert index.match("candidate", edited) is None
    assert minimal_reasons(session, "candidate", target, facts, max_subsets=8) == [
        ["x", "z"],
        ["y", "z"],
    ]
    assert minimal_reasons(session, "candidate", target, facts, max_subsets=7) is None
    assert minimal_reasons(session, "candidate", target, {}) == []
    with pytest.raises(ValueError, match="max_subsets"):
        minimal_reasons(session, "candidate", target, facts, max_subsets=0)
    with pytest.raises(ValueError, match="distinct claim"):
        minimal_reasons(session, "candidate", target, {**facts, "xx": facts["x"]})


def test_plan_prioritizes_new_reader_pairs_and_deduplicates_witnesses_across_rounds():
    session = ContrastSession(example(twin=True))
    report = session.compare()
    assert sum(bool(c.witness) for c in report.cases) == 5
    limited = contrast_plan(session, report, limit=1)
    assert (limited.candidate_count, limited.omitted) == (2, 1)
    (ticket,) = limited.packet.questions
    predictions = limited.predictions[ticket]
    # The first withdrawal splits four pairs. The other ticket splits three.
    assert {r for r, p in predictions.items() if p.after == "yes"} == {"bravo", "charlie"}
    first = resolve_contrasts(session, limited, votes(limited, predicted(limited, "bravo")))
    assert first.status == "ambiguous" and first.remaining == ["bravo", "charlie"]
    second = contrast_plan(session, report, readers=first.remaining, exclude=[ticket])
    assert second.candidate_count == 1 and ticket not in second.packet.questions
    result = resolve_contrasts(session, second, votes(second, predicted(second, "charlie")))
    assert result.selected == "charlie"
    # Identical surviving twins never receive an obsolete pair's witness.
    twins = contrast_plan(session, report, readers=["alpha", "delta"])
    assert not twins.packet.questions and twins.candidate_count == 0
    # One original pair involving an eliminated reader also distinguishes this pair.
    cross = contrast_plan(session, report, readers=["alpha", "bravo"])
    assert cross.candidate_count == 2
    assert set(cross.packet.questions) == set(contrast_plan(session, report).packet.questions)


def test_support_matching_with_different_reasons_excludes_the_wrong_whole_reading():
    job = example(twin=True)
    plan = contrast_plan(job, limit=1)
    answers = predicted(plan, "bravo")
    (ticket,) = answers
    both = resolve_contrasts(job, plan, votes(plan, answers))
    assert both.remaining == ["bravo", "charlie"]
    answers[ticket]["before"]["reasons"] = [["f3", "f1"], ["f2", "f3"]]
    answers[ticket]["after"]["reasons"] = [["f1", "f3"]]
    review = ContrastReviewInput(request=job, plan=plan, ballots=votes(plan, answers))
    cli = ContrastReviewInput.from_json(review.model_dump_json())
    exact = resolve_contrasts(**cli.model_dump())
    assert exact.status == "selected" and exact.selected == "bravo"
    assert set(exact.excluded) == {"alpha", "charlie", "delta"}
    assert any("omitted" in item for item in exact.issues)
    assert ContrastDecision.from_json(exact.model_dump_json()) == exact
    exhausted = resolve_contrasts(job, plan, review.ballots, max_subsets=4)
    assert exhausted.status == "unresolved" and exhausted.selected is None
    assert exhausted.skipped == {"bravo": [ticket], "charlie": [ticket]}
    # A joint answer splicing one candidate's before with another's after fits none.
    answers[ticket]["before"]["reasons"] = [["f1", "f2", "f3"]]
    conflict = resolve_contrasts(job, plan, votes(plan, answers))
    assert conflict.status == "conflict" and not conflict.remaining and not conflict.selected


@pytest.mark.parametrize("label", ["ambiguous", "cumulative", "missing", "abstain"])
def test_uncertain_interpretations_preserve_readings(label):
    job = example()
    plan = contrast_plan(job, limit=1)
    answers = predicted(plan, "bravo")
    (ticket,) = answers
    answers[ticket]["after"] = {"support": label}
    decision = resolve_contrasts(job, plan, votes(plan, answers))
    assert decision.remaining == plan.readers and decision.selected is None
    assert decision.status == ("unresolved" if label == "abstain" else "ambiguous")
    answers[ticket]["after"] = {"support": "yes", "missing": ["A safety clearance is implied."]}
    gap = resolve_contrasts(job, plan, votes(plan, answers))
    assert gap.remaining == plan.readers and gap.status == "ambiguous"


def test_incomplete_comparison_no_questions_and_unaligned_survivors_cannot_select():
    job = example(max_cases=1)
    plan = contrast_plan(job)
    assert not plan.complete and plan.partial
    decision = resolve_contrasts(job, plan, votes(plan, predicted(plan, "bravo")))
    assert decision.remaining == ["bravo"] and decision.status == "unresolved"
    assert decision.selected is None
    empty = contrast_plan(job, limit=0)
    assert empty.candidate_count == empty.omitted == 1
    assert resolve_contrasts(job, empty, []).status == "unresolved"
    with pytest.raises(ValueError, match="nonnegative"):
        contrast_plan(job, limit=-1)
    job = example()
    job.readings["charlie"].claims["three_t"].speaker = "Unaligned speaker"
    plan = contrast_plan(job)
    (ticket,) = plan.packet.questions
    assert set(plan.predictions[ticket]) == {"alpha", "bravo"}
    decision = resolve_contrasts(job, plan, votes(plan, predicted(plan, "alpha")))
    assert decision.skipped == {"charlie": [ticket]}
    assert decision.remaining == ["alpha", "charlie"] and decision.status == "unresolved"


def test_no_joint_support_and_path_only_witnesses_ask_one_endpoint():
    left, right = graph("l_", "x"), graph("r_", "yz")
    del left.claims["l_z"]
    session = ContrastSession({"readings": {"left": left, "right": right}})
    report = session.compare()
    assert report.cases[0].status == "no_joint_support"
    plan = contrast_plan(session, report)
    (ticket,) = plan.packet.questions
    assert plan.packet.questions[ticket].before is None
    choice = resolve_contrasts(session, plan, votes(plan, predicted(plan, "left")))
    assert choice.selected == "left"

    direct, via = graph("d_", "x"), graph("i_", "i")
    via.steps["via"] = via.steps["i_step0"].model_copy(
        update={"premises": ["i_x"], "conclusion": "i_i"}
    )
    session = ContrastSession({"readings": {"direct": direct, "via": via}})
    report = session.compare()
    assert report.cases[0].status == "no_acceptance_difference"
    plan = contrast_plan(session, report)
    (ticket,) = plan.packet.questions
    assert plan.packet.questions[ticket].before is None
    answers = predicted(plan, "direct")
    answers[ticket]["after"]["reasons"] = [["f1"]]
    choice = resolve_contrasts(session, plan, votes(plan, answers))
    assert choice.status == "ambiguous" and choice.remaining == ["direct", "via"]


def test_graph_packet_and_private_prediction_tampering_fail_even_after_json_replay():
    job = example()
    report = ContrastSession(job).compare()
    plan = contrast_plan(job, ContrastReport.from_json(report.model_dump_json()))
    ballots = votes(plan, predicted(plan, "bravo"))
    revised = job.model_copy(deep=True)
    revised.readings["alpha"].steps["one_step0"].premises = ["one_x"]
    with pytest.raises(ValueError, match="comparison report"):
        contrast_plan(revised, report)
    with pytest.raises(ValueError, match="different comparison"):
        resolve_contrasts(revised, plan, ballots)
    forged = plan.model_copy(deep=True)
    ticket = next(iter(forged.predictions))
    forged.predictions[ticket]["alpha"].after = "yes"
    with pytest.raises(ValueError, match="plan revision"):
        resolve_contrasts(job, forged, ballots)
    # A freshly calculated checksum cannot make invented predictions replay.
    forged.revision = _stamp(forged.model_dump(exclude={"revision"}))
    with pytest.raises(ValueError, match="do not replay"):
        resolve_contrasts(job, forged, ballots)
    # A replacement ticket with an updated packet checksum is stale for this panel.
    edited = plan.model_copy(deep=True)
    edited.packet.questions[ticket].after = []
    edited.packet = make_packet(edited.packet.source, edited.packet.questions)
    edited.revision = _stamp(edited.model_dump(exclude={"revision"}))
    with pytest.raises(ValueError, match="review ticket"):
        resolve_contrasts(job, edited, [])


def test_different_named_missing_links_require_adjudication():
    packet = independent_packet()

    def vote(reviewer, assumption):
        return ballot(
            packet,
            reviewer,
            {
                "control": {
                    "after": {"support": "missing", "missing": [assumption]},
                    "rationale": "An unstated condition matters.",
                }
            },
        )

    first = vote("one", "A permit is needed.")
    same = vote("two", " a permit    is needed. ")
    assert reconcile_ballots(packet, [first, same]).agreed == ["control"]
    different = vote("three", "The path must be dry.")
    result = reconcile_ballots(packet, [first, different])
    assert result.conflicts == ["control"] and not result.answers


def test_supplied_report_must_be_complete_or_marked_partial_and_replay_its_witness():
    session = ContrastSession(example())
    report = session.compare()
    # Deleting the corresponding pair as well as the case must not hide truncation.
    pruned = report.model_copy(deep=True)
    pruned.cases = pruned.cases[:1]
    pruned.pairs = pruned.pairs[:1]
    with pytest.raises(ValueError, match="requested panel"):
        contrast_plan(session, pruned)
    truncated = report.model_copy(deep=True)
    truncated.cases.pop()
    with pytest.raises(ValueError, match="report is incomplete"):
        contrast_plan(session, truncated)
    wrong = report.model_copy(deep=True)
    wrong.cases[0].witness.removed = None
    with pytest.raises(ValueError, match="exactly one"):
        contrast_plan(session, wrong)
    report.cases[0].witness.before.outcomes["alpha"].steps = ["invented"]
    with pytest.raises(ValueError, match="does not replay"):
        contrast_plan(session, report)


def test_saved_report_cannot_drop_an_unavailable_requested_target():
    panel = example()
    panel.targets = {"alpha": ["one_t", "one_x"]}
    report = ContrastSession(panel).compare()
    assert not report.complete and report.cases
    assert not contrast_plan(panel, report).complete
    report.complete = True
    report.partial = []
    with pytest.raises(ValueError, match="partial coverage"):
        contrast_plan(panel, report)


def test_no_mixing_different_readings_across_two_distinct_questions():
    job = example()
    plan = contrast_plan(job)
    answers = predicted(plan, "alpha")
    assert len(answers) == 2
    # One question has only one positive prediction. For the other, the
    # same reading also predicts yes. This combination fits no reading.
    for key, predictions in plan.predictions.items():
        if sum(p.after == "yes" for p in predictions.values()) == 1:
            answers[key] = predicted(plan, "bravo")[key]
    result = resolve_contrasts(job, plan, votes(plan, answers))
    assert result.status == "conflict" and not result.remaining
    assert set(result.excluded) == set(job.readings)
