"""Structured extraction has no model credentials, labels or network dependency."""

import json
import random
import runpy
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from holdsup import Analyzer, Argument
from holdsup.guidance import local_changes, relation_choices
from holdsup.reader import (
    Completion,
    ExplicitReading,
    GuidedReader,
    ReaderOptions,
    RelationResult,
    extract_relations,
)
from holdsup.relations import (
    RankedMoves,
    decode_relations,
    parse_relations,
    validate_edit,
)
from holdsup.selection import LinkAnswer, apply_link_answer, review_relations

ROOT = Path(__file__).resolve().parents[1]
UNITS = {
    "1": "Keep the park open.",
    "2": "Staff are expensive.",
    "3": "The grant pays for staff.",
    "4": "We need space.",
}
D = "1 2!1 3>1 4>1"
T = "1 2!1 3~2 4>1"
R = "1 2!1 3!2 4>1"


def answer(reading, cue="implicit"):
    return {"reading": reading, "cue": cue}


def parse(code):
    return parse_relations(UNITS, code)


def test_underlying_graph_distinguishes_defending_from_supporting():
    def verdict(s):
        arg = parse(s).argument(UNITS)
        return (
            Analyzer(arg, {"assumptions": list(arg.steps)})
            .evaluate(assume=["3"], explore=False)
            .verdict
        )

    assert verdict(D) == "conditional"
    assert verdict(T) == "unsupported"
    arg = parse(T).argument(UNITS)
    assert arg.objections["objection_3"].target == "move_2"
    assert arg.objections["objection_3"].via == "move_3"
    assert arg.claims["3"].quote == UNITS["3"]
    assert Argument.from_json(arg.model_dump_json()) == arg


def test_group_aliases_and_integer_order():
    assert parse("1 4~3 3+2>1") == parse("1 2+3>1 4~2")
    units = {"1": "a", "10": "b", "2": "c", "4": "d"}
    assert parse_relations(units, "1 10+2>1 4~10").code() == "1 2+10>1 4~2"


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "1 2>1",
        "1 2>1 3>1 4>0",
        "1 2>2 3>1 4>1",
        "1 2!3 3~2 4>1",
        "1 2~1 3>1 4>1",
        "1 2+2>1 3>1 4>1",
        "1 1+2>1 3>1 4>1",
        "2!1 3>1 4>1",
        "2 1>2 3?2 4>1",
        "1 3>1 4>3 2~99",
    ],
)
def test_invalid_graphs(bad):
    with pytest.raises(ValueError):
        parse(bad)


def test_edit_boundaries_and_complete_menus():
    for policy, task in [("fixed", "F"), ("target", "T"), ("group", "G")]:
        initial = parse(D)
        choices = list(local_changes(initial, task))
        assert len(choices) == len(set(choices)) > 1
        for g in choices:
            validate_edit(initial, g, policy)
    validate_edit(parse(T), parse(R), "fixed")
    validate_edit(parse(D), parse(T), "target")
    validate_edit(parse(D), parse("1 2!1 3+4>1"), "group")
    for a, b, mode in [
        (D, T, "fixed"),
        (D, "1 2>1 3~2 4>1", "target"),
        (D, "1 2>1 3+4>1", "group"),
        (T, "1 2+4!1 3~2", "group"),
        ("1 2+3>1 4~3", "1 2>1 3>1 4~3", "group"),
        (D, "2 1>2 3>1 4>1", "generic"),
    ]:
        with pytest.raises(ValueError):
            validate_edit(parse(a), parse(b), mode)


def test_isolated_reviews_see_no_sibling_output_and_fail_closed():
    answers = iter(
        [
            answer(D, "space"),
            answer("1 2>1 3>1 4>1"),
            answer(T),
            answer(T),
            answer("1 2!1 3+4>1", "a nonexistent phrase"),
            {"choices": {}},
        ]
    )
    prompts = []

    def call(prompt):
        prompts.append(prompt)
        return Completion(text=json.dumps(next(answers)), input_tokens=33)

    result = extract_relations(
        UNITS, call, options=ReaderOptions(arms=["B", "F", "T", "G", "J"])
    )
    assert len(prompts) == 6
    assert result.readings == {
        "D": D,
        "B": "1 2>1 3>1 4>1",
        "F": D,
        "T": T,
        "G": D,
        "J": D,
        "greedy": D,
    }
    assert [c.task for c in result.calls if c.error] == ["F", "G", "J"]
    assert all(c.completion.input_tokens == 33 for c in result.calls)
    for prompt in prompts[1:]:
        assert json.loads(prompt.splitlines()[-1]) == {"units": UNITS, "initial": D}
    assert RelationResult.from_json(result.model_dump_json()) == result


def test_invalid_direct_missing_everywhere():
    for raw in [
        "{}",
        '{"reading":"x","reading":"y","cue":"implicit"}',
        json.dumps({**answer(D), "decisions": []}),
        json.dumps(answer(D, "outside")),
    ]:
        result = extract_relations(
            UNITS, lambda _, raw=raw: raw, options=ReaderOptions(arms=["B", "S", "T", "J"])
        )
        assert set(result.readings.values()) == {None} and len(result.calls) == 1
        assert result.calls[0].error
    with pytest.raises(ValueError, match="unexpected"):
        extract_relations(UNITS, responses={"D": answer(D), "gold": answer(R)})


def test_anchored_question_and_timeout():
    offline = extract_relations(UNITS)
    assert set(offline.pending) == {"D"}
    result = extract_relations(
        UNITS, responses={"D": answer(D)}, options=ReaderOptions(arms=["T"])
    )
    assert set(result.pending) == {"T"} and result.readings["T"] is None

    def timeout(_):
        raise TimeoutError

    timed = extract_relations(
        UNITS, timeout, responses={"D": answer(D)}, options=ReaderOptions(arms=["T"])
    )
    assert timed.readings["T"] == D and timed.calls[-1].error == "TimeoutError"
    opts = ReaderOptions(arms=["S"])
    data = {"D": answer(D), "I1": answer(T), "I2": answer(T)}
    result = extract_relations(UNITS, responses=data, options=opts)
    request = json.loads(result.pending["Q_combined"].splitlines()[-1])
    assert set(request) == {"units", "thesis", "groups", "highlighted"} and request[
        "highlighted"
    ] == [3]
    q = result.review.questions["combined"]
    response = LinkAnswer(kind="~", target=[2], cue="grant")
    assert apply_link_answer(UNITS, D, q, response) == T
    for kind in ["wrong_group", "unclear"]:
        assert apply_link_answer(UNITS, D, q, LinkAnswer(kind=kind)) == D
    with pytest.raises(ValueError, match="different"):
        apply_link_answer(UNITS, T, q, response)
    with pytest.raises(ValueError, match="different"):
        apply_link_answer({**UNITS, "1": "New."}, D, q, response)
    with pytest.raises(ValueError, match="cue"):
        apply_link_answer(UNITS, D, q, LinkAnswer(kind="~", target=[2], cue="elsewhere"))
    result = extract_relations(
        UNITS, responses={**data, "Q_combined": response.model_dump()}, options=opts
    )
    assert result.readings["Q_combined"] == T and not result.pending


def test_selector_separates_verdict_and_path_votes():
    out = review_relations(UNITS, [T, R, R], impact_control=True)
    assert out.selections == {"first": T, "links": R, "verdict": T, "path": R}
    assert out.questions["combined"].sources == [3]
    move = out.moves[1]
    assert move.verdict_impact == 0 and move.path_impact == pytest.approx(2 / 3)
    assert move.example and out.interventions == 12 and not out.sampled
    assert not review_relations(UNITS, [D, D, D]).questions
    assert review_relations(UNITS, [D, T], seed=7, max_pairs=4).sampled
    assert review_relations(UNITS, [D, T], seed=7, max_pairs=4) == review_relations(
        UNITS, [D, T], seed=7, max_pairs=4
    )
    with pytest.raises(ValueError, match="groups"):
        review_relations(UNITS, [D, "1 2!1 3+4>1"])


def test_invalid_local_substitution_does_not_receive_priority():
    out = review_relations(UNITS, ["1 2>3 3>1 4>1", "1 2>1 3>2 4>1"])
    assert out.moves[1].illegal_changes == 1
    assert out.moves[1].disagreement == out.moves[1].path_impact == 0
    assert out.questions["combined"].sources == [2]


def test_impact_cutoff_keeps_independent_policies():
    review = review_relations(UNITS, [D, T], impact_control=True, max_alternatives=1)
    assert review.impact_truncated and review.alternatives_checked == 1
    assert "impact" not in review.questions and "combined" in review.questions
    assert all(row.uniform_impact is None for row in review.moves)


def prop(src, dest, kind=">"):
    return {"sources": src, "target": dest, "kind": kind, "cue": "implicit"}


def test_joint_decoder_beats_greedy_and_respects_attack_group():
    # Source 2 locally prefers a singleton. Sources 3 and 4 prefer the group
    # containing it. The undercut cannot silently retarget just one member.
    menu = RankedMoves(
        choices={
            "2": [prop([2], [1]), prop([2, 3], [1])],
            "3": [prop([2, 3], [1]), prop([3], [1])],
            "4": [prop([4], [2, 3], "~"), prop([4], [1])],
        }
    )
    first = parse("1 2>1 3>1 4>1")
    d = decode_relations(UNITS, first, menu, keep_candidates=True)
    assert d.greedy == first.code()
    assert d.reading == "1 2+3>1 4~2" and d.rank_sum == 4
    assert d.admissible == len(set(d.candidates)) == 3
    assert not any(s.endswith("4~2") and "2+3" not in s for s in d.candidates)
    cut = decode_relations(UNITS, first, menu, node_budget=1)
    assert cut.truncated and cut.reading == first.code()
    menu.choices["2"][0].cue = "a fake quote"
    with pytest.raises(ValueError, match="cue"):
        decode_relations(UNITS, first, menu)


def play(stream, rng):
    fragments = []
    choices = next(stream)
    while True:
        assert len(choices) == len(set(choices)) > 0
        answer = rng.choice(choices)
        fragments.append(answer)
        try:
            choices = stream.send(answer)
        except StopIteration:
            return "".join(fragments)


@given(st.integers(0, 2**24))
def test_guided_generation_stays_in_language(seed):
    rng = random.Random(seed)
    initial = parse(R)
    for key in ("D", "B", "F", "T", "G", "I1", "I2", "U"):
        raw = play(relation_choices(key, UNITS, initial), rng)
        data = ExplicitReading.from_json(raw).to_reading()
        graph = parse(data.reading)
        if key != "D":
            policy = {"B": "generic", "T": "target", "F": "fixed", "G": "group"}.get(
                key, "independent"
            )
            validate_edit(initial, graph, policy)
    ranked = RankedMoves.from_json(play(relation_choices("J", UNITS, initial), rng))
    assert decode_relations(UNITS, initial, ranked).admissible >= 1


def test_guided_driver_simulation_and_budget():
    driver = runpy.run_path(str(ROOT / "benchmarks/pilot.py"))

    def constrained(_, choices):
        text, _ = driver["constrained_tokens"](
            choices, lambda s: s.encode(), lambda pending, allowed: allowed[0], 1024
        )
        return text

    opts = ReaderOptions(response_format="explicit", arms=["F", "T", "G", "J", "S"])
    run = extract_relations(UNITS, GuidedReader(constrained), options=opts)
    assert all(not c.error for c in run.calls) and all(run.readings.values())
    with pytest.raises(ValueError, match="token limit"):
        driver["constrained_tokens"](
            relation_choices("D", UNITS), lambda s: s.encode(), lambda _, a: a[0], 2
        )


def test_default_does_one_call_and_review_provider_failure_retains_draft():
    calls = []

    class NoQuota(Exception):
        pass

    def provider(message):
        calls.append(message)
        if len(calls) > 1:
            raise NoQuota("provider returned secret content")
        return json.dumps(answer(D))

    assert extract_relations(UNITS, provider).readings == {"D": D}
    assert len(calls) == 1
    result = extract_relations(
        UNITS, provider, options=ReaderOptions(arms=["T"]), responses={"D": answer(D)}
    )
    assert result.readings["T"] == D and result.calls[-1].error == "NoQuota"
    assert "secret" not in result.model_dump_json()


def test_descriptive_stances_and_unrestricted_control():
    opts = ReaderOptions(
        response_format="descriptive",
        classify_sides=True,
        arms=["S"],
        questions=[],
        fourth_control="unrestricted",
    )
    reply = {
        "thesis": 1,
        "moves": ["2 opposes 1", "3 undercuts 2", "4 supports 1"],
        "cue": "grant",
    }
    direct = {**reply, "sides": {"2": "against", "3": "for", "4": "for"}}
    answers = {"D": direct, "I1": reply, "I2": reply}
    pending = extract_relations(UNITS, options=opts, responses=answers)
    assert "groups" not in pending.pending["U"] and "initial" not in pending.pending["U"]
    run = extract_relations(
        UNITS,
        options=opts,
        responses={
            **answers,
            "U": {"thesis": 2, "moves": ["1 opposes 2", "3+4 supports 1"], "cue": "implicit"},
        },
    )
    assert run.readings["D"] == T and run.readings["U"] == "2 1!2 3+4>1"
    assert run.review.readers == 3
    assert RelationResult.from_json(run.model_dump_json()) == run
    for invalid in ({"3": "against"}, dict.fromkeys(["2", "3", "4"], "for")):
        bad = extract_relations(
            UNITS, options=opts, responses={"D": {**direct, "sides": invalid}}
        )
        assert bad.readings["D"] is None and bad.calls[0].error
    with pytest.raises(ValueError, match="descriptive"):
        ReaderOptions(classify_sides=True)


@given(st.integers(0, 4000))
def test_descriptive_constrained_replies_validate(seed):
    reader = GuidedReader(lambda _, stream: play(stream, random.Random(seed)))
    opts = ReaderOptions(
        arms=["T", "G", "F"], response_format="descriptive", classify_sides=True
    )
    result = extract_relations(UNITS, reader, options=opts)
    assert all(not c.error for c in result.calls)


def test_typed_move_refuses_a_noninteger_target():
    from holdsup import Move, RelationGraph

    with pytest.raises(ValueError, match="unit"):
        RelationGraph(1, (Move((2,), ">", (True,)),))


def test_edits_only_allow_one_legal_change_and_persist_original():
    opts = ReaderOptions(arms=["T", "F", "G"], review_format="edit")
    move = {"action": "replace", "moves": ["3 undercuts 2"], "cue": "grant"}
    merge = {"action": "merge", "moves": ["3+4 supports 1"], "cue": "implicit"}
    run = extract_relations(
        UNITS, options=opts, responses={"D": answer(D), "T": move, "F": move, "G": merge}
    )
    assert run.readings == {"D": D, "F": D, "T": T, "G": "1 2!1 3+4>1"}
    assert [c.task for c in run.calls if c.error] == ["F"]
    for patch in [
        {"cue": "nonexistent"},
        {"action": "keep"},
        {"moves": ["3 undercuts 1"]},
        {"evidence": []},
    ]:
        result = extract_relations(
            UNITS,
            options=ReaderOptions(arms=["T"], review_format="edit"),
            responses={"D": answer(D), "T": move | patch},
        )
        assert result.calls[-1].error and result.readings["T"] == D
    changed = run.readings["G"]
    assert (
        extract_relations(
            UNITS,
            options=ReaderOptions(arms=["G"], review_format="edit"),
            responses={
                "D": answer(changed),
                "G": {
                    "action": "split",
                    "moves": ["3 supports 1", "4 supports 1"],
                    "cue": "implicit",
                },
            },
        ).readings["G"]
        == D
    )


def test_guided_change_format_and_budget():
    for i in range(6):
        reader = GuidedReader(lambda _, stream, seed=i: play(stream, random.Random(seed)))
        result = extract_relations(
            UNITS,
            reader,
            options=ReaderOptions(
                arms=["F", "T", "G"], response_format="descriptive", review_format="edit"
            ),
        )
        assert set(result.readings) == {"D", "F", "T", "G"}
        assert all(not c.error for c in result.calls)
    result = extract_relations(
        UNITS,
        options=ReaderOptions(arms=["T"], review_format="edit", max_alternatives=1),
        responses={"D": answer(D)},
    )
    assert result.readings["T"] == D and "budget" in result.calls[-1].error
