"""Exercise the ensemble on whole moves, including changes no single reader made."""

import itertools
import json
import random
from pathlib import Path

import pytest

from holdsup import (
    Argument,
    RelationConsensus,
    RelationGraph,
    RelationPanel,
    consensus_relations,
    parse_relations,
)
from holdsup.cli import main


def units(n=4):
    return {str(i): f"Fact number {i}." for i in range(1, n + 1)}


def test_three_disagreements_reconstruct_a_new_combination():
    ballot = ["1 2!1 3>1 4>1", "1 2>1 3!1 4>1", "1 2>1 3>1 4!1"]
    result = consensus_relations(units(), ballot)
    assert result.selected == result.proposed == "1 2>1 3>1 4>1"
    assert result.score == 9 and result.best_input_score == 8 and result.total == 12
    assert result.matches == [3, 3, 3] and result.acceptance is None
    assert result.best_input == 0 and result.selected not in ballot
    assert result.votes["2"][0].readers == [1, 2]
    assert result.votes["2"][0].weight == 2
    assert result.votes["2"][0].selected
    forced = consensus_relations(units(), ballot, node_budget=1)
    assert forced.truncated and forced.selected == ballot[0]
    assert forced.explored == 1 and forced.score == forced.best_input_score


def test_undercut_expands_to_group_and_tie_break_uses_priority():
    rows = ["1 2+3>1 4~2", "1 2>1 3>1 4~2", "1 3+2>1 4~3"]
    result = consensus_relations(units(), rows)
    assert result.selected == rows[0]
    assert [v.target for v in result.votes["4"]] == [[2, 3], [2]]
    assert result.votes["4"][0].readers == [0, 2]
    assert result.matches == [4, 1, 4]
    assert consensus_relations(units(), rows[:2]).selected == rows[0]
    assert consensus_relations(units(), rows[1:]).selected == rows[1]
    other = consensus_relations(units(), rows, weights=[1, 4, 1])
    assert other.selected == rows[1] and other.total == 24
    assert result.revision != other.revision
    same = consensus_relations(units(), [rows[2], rows[1], rows[0]], weights=[1, 1, 1])
    assert result == same


def test_different_thesis_requires_explicit_review_when_guarded():
    rows = ["1 2>1", "2 1>2", "2 1>2"]
    assert consensus_relations(units(2), rows).selected == rows[1]
    check = consensus_relations(units(2), rows, max_new_acceptance=1)
    assert check.selected == rows[0] and check.proposed == rows[1]
    assert check.acceptance.retained_first and check.acceptance.thesis_changed
    assert check.acceptance.rate is None and check.acceptance.endpoints == 0
    assert check.proposed_score > check.score and check.matches == [2, 0, 0]
    constant = consensus_relations(units(1), ["1"], max_new_acceptance=0)
    assert constant.selected == "1" and not constant.acceptance.retained_first
    assert constant.acceptance.endpoints == constant.acceptance.added == 0


def test_acceptance_guard_counts_new_support_even_when_net_change_is_zero():
    rows = ["1 2!1 3>1 4>1", "1 2!1 3~2 4>1", "1 2!1 3~2 4>1"]
    safe = consensus_relations(units(), rows, max_new_acceptance=0.125)
    assert safe.selected == safe.proposed == rows[1]
    check = safe.acceptance
    assert check.added == check.lost == 3 and check.endpoints == 24
    assert check.rate == 0.125 and check.witness and not check.sampled
    kept = consensus_relations(units(), rows, max_new_acceptance=0.12)
    assert kept.selected == rows[0] and kept.acceptance.retained_first
    assert kept.proposed_score == safe.score and kept.selected != kept.proposed
    sampled = consensus_relations(units(), rows, max_new_acceptance=0.5, max_pairs=4, seed=17)
    assert sampled.acceptance.sampled and sampled.acceptance.endpoints <= 8
    assert sampled == consensus_relations(
        units(), rows, max_new_acceptance=0.5, max_pairs=4, seed=17
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"weights": [1, 2]},
        {"weights": [True]},
        {"weights": [-2]},
        {"node_budget": 0},
        {"max_pairs": 0},
        {"max_new_acceptance": -0.1},
        {"max_new_acceptance": 1.1},
        {"max_new_acceptance": float("nan")},
    ],
)
def test_invalid_configuration(kwargs):
    with pytest.raises(ValueError):
        consensus_relations(units(1), ["1"], **kwargs)


@pytest.mark.parametrize("bad", [[], ["1 2>1", "2 1>3"], "12", ["1 2~1"]])
def test_no_silent_dropping_of_invalid_readings(bad):
    with pytest.raises(ValueError):
        consensus_relations(units(2), bad)


def test_exhaustive_valid_subsets_match_branch_and_bound():
    # Independent enumeration accepts covers via the public graph validator.
    candidates = [
        "1 2+3>1 4~2",
        "2 1!2 3>1 4~1",
        "1 2>3 3>1 4!1",
        "4 1>4 2~1 3!2",
        "1 2>1 3>2 4>1",
        "1 2!3 3>4 4>1",
        "2 1>2 3~1 4>2",
    ]
    rng = random.Random(6543)
    for _ in range(30):
        codes = rng.choices(candidates, k=4)
        graphs = [parse_relations(units(), s) for s in codes]
        weights = [rng.randint(1, 4) for _ in graphs]
        pool = {m for g in graphs for m in g.moves}
        scores = {}
        for t in {g.thesis for g in graphs}:
            for n in range(1, 4):
                for combo in itertools.combinations(pool, n):
                    if {i for m in combo for i in m.sources} | {t} != {1, 2, 3, 4}:
                        continue
                    try:
                        graph = RelationGraph(t, combo)
                    except ValueError:
                        continue
                    equal = [
                        sum(graph.by_source.get(i) == g.by_source.get(i) for i in range(1, 5))
                        for g in graphs
                    ]
                    total = sum(x * y for x, y in zip(weights, equal, strict=True))
                    scores[graph.code()] = (total, equal)
        result = consensus_relations(units(), codes, weights=weights)
        assert not result.truncated
        assert (result.score, result.matches) == max(scores.values())
        assert result.selected == min(c for c, v in scores.items() if v == max(scores.values()))


def test_consensus_cli(capfd):
    path = Path(__file__).parents[1] / "examples/consensus.json"
    panel = RelationPanel.from_json(path.read_bytes())
    assert main(["consensus", str(path)]) == 0
    result = RelationConsensus.from_json(capfd.readouterr().out)
    assert result == consensus_relations(**panel.model_dump())
    assert main(["consensus", str(path), "--argument"]) == 0
    assert Argument.from_json(capfd.readouterr().out) == parse_relations(
        panel.units, result.selected
    ).argument(panel.units)
    assert main(["schema", "relation-panel"]) == 0
    assert json.loads(capfd.readouterr().out)["title"] == "RelationPanel"


def test_large_joint_move_with_undercut_keeps_a_stable_step_id():
    data = units(41)
    group = "+".join(map(str, range(2, 41)))
    joined = f"1 {group}>1 41~40"
    graph = parse_relations(data, joined).argument(data)
    target = graph.objections["objection_41"].target
    assert target.startswith("move_group_") and len(target) <= 96
    assert graph.steps[target].premises == list(map(str, range(2, 41)))
    other = f"1 {group}>1 41!1"
    result = consensus_relations(
        data, [joined, other, other], max_new_acceptance=1, max_pairs=1
    )
    assert result.selected == other and result.acceptance.endpoints == 2


def test_cli_nullable_impacts_round_trip(capfd):
    from holdsup import RelationResult

    path = Path(__file__).parents[1] / "examples/relations.json"
    assert main(["relations", str(path)]) == 0
    result = RelationResult.from_json(capfd.readouterr().out)
    assert result.review is not None
    assert any(row.uniform_impact is None for row in result.review.moves)


def test_guard_with_no_sampling_still_checks_only_draft_leaves():
    # The draft makes 2 a derived claim. A grant of 2 alone is deliberately
    # outside the decision panel, even if the proposal would make 2 a leaf.
    from holdsup import Analyzer

    text = units(3)
    draft, alternative = "1 2!1 3>2", "1 2>1 3!2"
    run = consensus_relations(text, [draft, alternative, alternative], max_new_acceptance=0)
    assert run.acceptance.endpoints == 2 and not run.acceptance.sampled
    assert run.acceptance.added == 0 and run.selected == alternative

    def direct_reading(graph):
        arg = parse_relations(text, graph).argument(text)
        return (
            Analyzer(arg, {"assumptions": list(arg.steps)})
            .evaluate(assume=["2"], explore=False)
            .verdict
        )

    assert direct_reading(draft) == "defeated"
    assert direct_reading(alternative) == "conditional"
