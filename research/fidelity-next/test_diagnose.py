"""Offline checks for the research calculations, independent of external XML."""

import hashlib
import json
from fractions import Fraction
from itertools import combinations
from pathlib import Path
from statistics import mean

import pytest
from diagnose import (
    DEV,
    HELD,
    ROOT,
    as_argument,
    candidates,
    discrepancy,
    headroom,
    predicted,
    random_shortlist_gain,
    signature,
    unit_symbols,
)

HERE = Path(__file__).parent


def test_classify_whole_group_target_and_precedence():
    gold = predicted("1 2+3>1 4~2 5!1")
    assert discrepancy(gold, predicted("1 3+2>1 4~3 5!1")) == "exact"
    assert discrepancy(gold, predicted("1 2+3>1 4!3 5!1")) == "kind"
    assert discrepancy(gold, predicted("1 2+3>1 4~5 5!1")) == "target"
    assert discrepancy(gold, predicted("1 2+3>1 4~5 5>1")) == "kind_and_target"
    assert discrepancy(gold, predicted("1 2>1 3>1 4~5 5>1")) == "different_groups"
    assert discrepancy(gold, predicted("2 1>2 3>2 4~5 5>2")) == "thesis"


def test_local_edits_are_unique_and_replayable():
    units = unit_symbols("12345")
    root, original = predicted("1 2+3>1 4~2 5!1")
    seen = {frozenset(signature(original))}
    labels = set()
    for code, tags in candidates(units, root, original):
        thesis, trial = predicted(code)
        assert thesis == root
        as_argument(units, thesis, trial)
        key = frozenset(signature(trial))
        assert key not in seen
        seen.add(key)
        labels.update(tags)
        assert ("one_link" in tags) != ("one_group_change" in tags)
    assert {"target_only", "type_only", "type_and_target", "split", "join"} <= labels
    assert frozenset(signature(predicted("1 2>1 3>1 4~2 5!1")[1])) in seen
    assert frozenset(signature(predicted("1 2>1 3>1 4~3 5!1")[1])) not in seen


@pytest.mark.parametrize("size", range(7))
def test_shortlist_uses_exact_best_of_uniform_draws(size):
    base = Fraction(1, 3)
    choices = [Fraction(x, 6) for x in (0, 2, 3, 3, 5)]
    subsets = combinations(choices, min(size, len(choices)))
    expected = mean(max([base, *subset]) - base for subset in subsets)
    assert random_shortlist_gain(base, choices, size) == expected
    assert random_shortlist_gain(base, [], size) == 0


def test_headroom_keeps_no_edits_and_weights_by_argument():
    f = Fraction
    result = headroom([(f(1), [f(0), f(1, 4)]), (f(1, 2), []), (f(0), [f(1)])])
    assert result["best_macro_score"] == pytest.approx(5 / 6)
    assert result["uniform_edit_macro_score"] == pytest.approx((1 / 8 + 1 / 2 + 1) / 3)
    assert result["improving_edits"] == result["newly_perfect_arguments"] == 1
    assert result["harmful_edits"] == 2
    assert result["best_gain_points"] == pytest.approx(100 / 3)


@pytest.mark.parametrize("name,submission", [("development", DEV), ("retrospective", HELD)])
def test_aggregate_reconciles(name, submission):
    d = json.loads((HERE / f"{name}.json").read_text())
    assert d["submission_sha256"] == hashlib.sha256(submission.read_bytes()).hexdigest()
    if name == "retrospective":
        report = json.loads((ROOT / "benchmarks/fidelity_microtexts.results.json").read_text())
        assert d["baseline"] == report["summary"]
        assert d["suite_revision"] == report["suite_revision"]
    n = d["baseline"]["arguments"]
    score = d["baseline"]["score"]
    buckets = d["disjoint_slices"].values()
    assert sum(s["arguments"] for s in buckets) == n
    assert sum(s["share_of_score_gap_points"] for s in buckets) == pytest.approx(
        100 * (1 - score)
    )
    h = d["oracle"]["any"]
    hist = d["improving_edits_per_argument"]
    assert sum(hist.values()) == n
    assert sum(int(k) * v for k, v in hist.items()) == h["improving_edits"]
    assert h["improvable_arguments"] == n - hist["0"]
    assert h["distinct_alternatives"] == sum(
        d["oracle"][family]["distinct_alternatives"]
        for family in ("one_group_change", "one_link")
    )
    for family in d["oracle"].values():
        assert family["best_macro_score"] == pytest.approx(
            score + family["best_gain_points"] / 100
        )
        assert family["best_macro_score"] <= h["best_macro_score"] <= 1
        curve = family["uniform_shortlist_oracle_gain_points"]
        assert (
            0
            <= curve["1"]
            <= curve["3"]
            <= curve["5"]
            <= curve["10"]
            <= family["best_gain_points"]
        )
