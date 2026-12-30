"""Paired grounded interventions, tested against independent enumeration."""

from __future__ import annotations

import random
from itertools import combinations, product
from typing import Any

import pytest
from pydantic import ValidationError

from holdsup._contrast_search import PairSearch, SearchResult
from holdsup._counterfactual import FidelityState, reference_frame
from holdsup.contrast import (
    ContrastCase,
    ContrastInput,
    ContrastReport,
    ContrastSession,
    compare_passages,
    replay_contrast,
)
from holdsup.models import Argument
from holdsup.symbolic import Budget, BudgetExceeded

TEXT = {
    "x": "The cluster count is 400.",
    "y": "Budgets are growing.",
    "z": "Power contracts are signed.",
    "w": "Labor costs increased.",
    "m": "New factories are proposed.",
    "t": "An investment surge is underway.",
}


def graph(*groups: str, prefix: str = "") -> dict[str, Any]:
    return {
        "source": {"text": " ".join(TEXT.values())},
        "thesis": prefix + "t",
        "claims": {prefix + k: {"proposition": v, "quote": v} for k, v in TEXT.items()},
        "steps": {
            prefix + "s" + group: {
                "premises": [prefix + k for k in group],
                "conclusion": prefix + "t",
            }
            for group in groups
        },
    }


def panel(a: dict[str, Any], b: dict[str, Any], **options: Any) -> ContrastInput:
    return ContrastInput(
        readings={"A": Argument.model_validate(a), "B": Argument.model_validate(b)}, **options
    )


def keys(session: ContrastSession, name: str = "A") -> dict[str, str]:
    return {c.ids[name]: k for k, c in session.claims.items() if name in c.ids}


def only(session: ContrastSession) -> ContrastCase:
    report = session.compare()
    assert report.complete
    (case,) = report.cases
    return case


def test_three_readers_of_the_introduction() -> None:
    # Same three dependency patterns as the introduction's mobilization claim.
    # All six singleton and doubleton scenarios must preserve every reader's answer.
    request = ContrastInput.model_validate(
        {
            "readings": {
                "C": graph("xy", "xz", prefix="c"),
                "B": graph("xz", "yz", prefix="b"),
                "A": graph("xyz"),
            }
        }
    )
    assert ContrastInput.from_json(request.model_dump_json()) == request
    session = ContrastSession(request)
    names = keys(session)
    report = session.compare()
    assert report.complete and not report.partial and not report.issues
    assert ContrastReport.from_json(report.model_dump_json()) == report
    assert [c.readers for c in report.cases] == [["A", "B"], ["A", "C"], ["B", "C"]]
    assert all(c.kind == "same_inputs_different_groups_or_roles" for c in report.cases)
    assert report.claims[names["x"]].ids == {"A": "x", "B": "bx", "C": "cx"}
    assert report.claims[names["x"]].start == 0
    assert report.claims[names["x"]].end == len(TEXT["x"])
    for case, removed in zip(report.cases, "xyx", strict=True):
        assert case.status == "single_withdrawal"
        witness = case.witness
        assert witness and witness.before and witness.removed == names[removed]
        assert case.roots == witness.before.grants == [names[k] for k in "xyz"]
        assert witness.after.grants == [names[k] for k in "xyz" if k != removed]
        assert {o.status for o in witness.before.outcomes.values()} == {"conditional"}
        assert {o.status for o in witness.after.outcomes.values()} == {
            "unsupported",
            "conditional",
        }
        for state in [witness.before, witness.after]:
            assert session.replay(case.readers, case.target, state.grants) == state
    first = report.cases[0].witness
    assert first and first.before
    assert first.before.outcomes["B"].steps == ["bsxz", "bsyz"]
    assert first.after.outcomes["B"].steps == ["bsyz"]
    assert first.after.outcomes["B"].claims == ["bt", "by", "bz"]
    assert "sxyz out" in first.after.outcomes["A"].reasons
    assert "bt via bsyz" in first.after.outcomes["B"].reasons
    for x, y, z in product([False, True], repeat=3):
        grants = [names[k] for k, on in zip("xyz", (x, y, z), strict=True) if on]
        state = session.replay(["C", "B", "A"], names["t"], reversed(grants))
        assert state.grants == grants
        assert [o.status == "conditional" for o in state.outcomes.values()] == [
            x and y and z,
            (x or y) and z,
            x and (y or z),
        ]
    assert first.after == replay_contrast(request, ["A", "B"], names["t"], first.after.grants)


def test_a_fresh_reading_uses_the_same_occurrences_and_fields() -> None:
    original = ContrastSession(panel(graph("x"), graph("y")))
    fresh = ContrastSession.single("fresh", graph("y", prefix="f"))
    ids = keys(original)
    assert keys(fresh, "fresh")["ft"] == ids["t"]
    assert fresh.replay(["fresh"], ids["t"], [ids["y"]]).outcomes["fresh"].steps == ["fsy"]
    with pytest.raises(ValueError, match="at least two"):
        fresh.compare()
    assert (
        original.replay(["A", "B"], ids["t"], [ids["y"]]).outcomes["A"].status == "unsupported"
    )
    for readers, target, grants in [
        ([], "t", []),
        (["missing"], "t", []),
        (["A", "A"], "t", []),
        (["A"], "x", []),
        (["A"], "t", [ids["t"]]),
        (["A"], "t", [ids["x"], ids["x"]]),
        (["A"], "t", ["y"]),
        ("A", "t", []),
        (["A"], "t", ids["y"]),
    ]:
        with pytest.raises(ValueError):
            original.replay(readers, ids[target], grants)


def test_identical_acceptance_can_have_distinct_active_reasons() -> None:
    session = ContrastSession(panel(graph("x"), graph("x", "xy")))
    case = only(session)
    assert case.kind == "extra_inputs"
    assert case.status == "no_acceptance_difference"
    w = case.witness
    assert w and w.before is None and w.removed is None
    assert w.after.grants == [keys(session)[k] for k in "xy"]
    assert w.after.outcomes["A"].steps == ["sx"]
    assert w.after.outcomes["B"].steps == ["sx", "sxy"]
    assert {o.status for o in w.after.outcomes.values()} == {"conditional"}
    # Reordering two jointly required inputs or renaming a step is immaterial.
    identical = only(ContrastSession(panel(graph("xy"), graph("yx", prefix="other"))))
    assert identical.kind == "same_immediate_groups"
    assert identical.status == "no_acceptance_difference" and identical.witness is None
    # A change in the role of an input is still an observable path change.
    backing = graph("x")
    backing["steps"]["sx"]["backing"] = ["y"]
    roles = only(ContrastSession(panel(graph("xy"), backing)))
    assert roles.status == "no_acceptance_difference" and roles.witness
    assert roles.kind == "same_inputs_different_groups_or_roles"
    assert "sx (x backed by y) -> t" in roles.witness.after.outcomes["B"].reasons


def test_an_objection_prevents_any_single_withdrawal_but_not_a_difference() -> None:
    b = graph("x")
    b["objections"] = {"limit": {"by": "y", "kind": "undercut", "target": "sx"}}
    session = ContrastSession(panel(graph("x", "y"), b))
    case = only(session)
    assert case.status == "difference_without_single_withdrawal"
    w = case.witness
    assert w and w.before is None and w.removed is None
    assert w.after.grants == [keys(session)["y"]]
    assert w.after.outcomes["B"].objections == ["limit"]
    assert "undercut y -> sx in" in w.after.outcomes["B"].reasons
    assert w.after.outcomes["A"].status == "conditional"
    assert w.after.outcomes["B"].status == "unsupported"


def test_no_joint_support_distinguishes_one_working_route_from_none() -> None:
    b = graph("y")
    del b["claims"]["x"]
    a = graph("x")
    case = only(ContrastSession(panel(a, b)))
    assert case.kind == "unmatched_inputs" and case.status == "no_joint_support"
    assert case.witness and case.witness.removed is None and case.witness.before is None
    assert case.witness.after.outcomes["B"].steps == ["sy"]
    del a["claims"]["y"]
    case = only(ContrastSession(panel(a, b)))
    assert case.roots == [] and case.status == "no_joint_support" and case.witness is None


def test_inference_backed_attack_and_mutual_attacks_use_grounded_labels() -> None:
    a, b = graph("x"), graph("x")
    for row in [a, b]:
        row["steps"].update(
            yz={"premises": ["y", "z"], "conclusion": "m"},
            alt={"premises": ["w"], "conclusion": "m"},
        )
    b["objections"] = {"attack": {"by": "m", "via": "yz", "kind": "rebut", "target": "t"}}
    session = ContrastSession(panel(a, b, targets={"A": ["t"]}))
    key = keys(session)
    state = session.replay(["A", "B"], key["t"], [key["x"], key["w"]])
    assert state.outcomes["B"].status == "conditional"
    live = session.replay(["B"], key["t"], [key[k] for k in "xyz"]).outcomes["B"]
    assert live.status == "defeated" and live.objections == ["attack"]
    assert "rebut m via yz -> t in" in live.reasons
    assert only(session).status == "difference_without_single_withdrawal"
    b["objections"]["answer"] = {"by": "t", "kind": "rebut", "target": "m"}
    cycle = only(ContrastSession(panel(a, b, targets={"A": ["t"]})))
    assert cycle.status == "difference_without_single_withdrawal"
    assert cycle.witness and cycle.witness.after.outcomes["B"].status == "undecided"


def test_unavailable_or_derived_roots_are_not_directly_grantable() -> None:
    a, b = graph("m"), graph("m")
    a["steps"]["bridge"] = {"premises": ["x"], "conclusion": "m"}
    b["steps"]["sm"]["force"] = "necessary"
    session = ContrastSession(panel(a, b))
    ids = keys(session)
    report = session.compare()
    assert report.pairs[0].role_changes == [ids["m"]]
    assert ids["m"] not in report.pairs[0].roots
    assert report.claims[ids["m"]].roots == ["B"]
    assert report.claims[ids["m"]].derived == ["A"]
    assert [i.local_id for i in report.issues if i.code == "withheld_step"] == ["sm"]
    assert only(session).status == "no_joint_support"
    with pytest.raises(ValueError, match="starting claim"):
        session.replay(["A", "B"], ids["t"], [ids["m"]])
    with pytest.raises(ValueError, match="derived claim"):
        session.replay(["A", "B"], ids["m"], [ids["x"]])
    assert session.replay(["A"], ids["m"], [ids["x"]]).outcomes["A"].status == "conditional"
    assert session.replay(["B"], ids["t"], [ids["m"]]).outcomes["B"].steps == []
    # A thesis stays unavailable as an input even for an unrelated query.
    a["thesis"] = b["thesis"] = "x"
    session = ContrastSession(panel(a, b))
    assert session.claims[ids["x"]].roots == []
    with pytest.raises(ValueError, match="starting claim"):
        session.replay(["B"], ids["t"], [ids["x"]])


def test_duplicate_ambiguous_blocked_and_reconstructed_claims_are_diagnosed() -> None:
    a, b = graph("x", "y"), graph("y")
    for row in [a, b]:
        row["source"]["text"] += " " + TEXT["w"]
        row["claims"]["x"]["proposition"] = "The cluster count is 600."
        row["claims"]["hyp"] = {
            "proposition": "Growth will continue.",
            "origin": "reconstructed",
        }
    a["claims"]["other"] = a["claims"]["z"].copy()
    a["steps"]["implicit"] = {"premises": ["hyp"], "conclusion": "t"}
    session = ContrastSession(panel(a, b))
    report = session.compare()
    assert report.complete and len(report.cases) == 1
    issues = {(i.local_id, i.code) for i in report.issues if i.reader == "A"}
    assert {
        ("z", "duplicate"),
        ("other", "duplicate"),
        ("hyp", "reconstructed"),
        ("w", "ambiguous"),
        ("x", "blocked"),
    } <= issues
    ids = keys(session)
    assert not set(ids).intersection({"z", "other", "hyp", "w"})
    assert report.claims[ids["x"]].roots == []
    assert report.cases[0].roots == [ids["y"]]
    assert report.cases[0].kind == "incomplete"
    assert report.pairs[0].unaligned["A"] == ["hyp", "other", "w", "z"]
    with pytest.raises(ValueError, match="starting claim"):
        session.replay(["A"], ids["t"], [ids["x"]])


def test_only_offsets_and_nonlocation_fields_align() -> None:
    a, b = graph("x"), graph("x")
    for row in [a, b]:
        row["source"]["text"] += " Again " + TEXT["x"]
    a["claims"]["x"]["selector"] = {"suffix": " Budgets"}
    b["claims"]["x"]["selector"] = {"prefix": "Again "}
    apart = only(ContrastSession(panel(a, b)))
    assert apart.kind == "unmatched_inputs" and apart.roots == []
    b["claims"]["x"]["selector"] = {"suffix": " Budgets are"}
    b["claims"]["x"]["quote"] = TEXT["x"].replace(" ", "   ")
    together = only(ContrastSession(panel(a, b)))
    assert together.kind == "same_immediate_groups" and len(together.roots) == 1
    b["claims"]["x"]["qualifier"] = "Planned"
    c = graph("x")
    c["source"] = a["source"]
    c["claims"]["x"]["selector"] = a["claims"]["x"]["selector"]
    report = compare_passages({"readings": {"A": a, "B": b, "C": c}})
    assert report.pairs[0].metadata_mismatches == {"A": ["x"], "B": ["x"]}
    assert report.pairs[1].metadata_mismatches == {"A": [], "C": []}
    assert [case.status for case in report.cases] == [
        "no_joint_support",
        "no_acceptance_difference",
        "no_joint_support",
    ]
    assert any(i.code == "metadata_mismatch" and i.reader == "B" for i in report.issues)


def test_unavailable_and_empty_targets_produce_explicit_partial_reports() -> None:
    a, b = graph("x"), graph("x")
    a["claims"]["t"]["speaker"] = "Desk"
    report = compare_passages(panel(a, b, targets={"A": ["t", "y"]}))
    assert not report.complete and report.partial and report.cases == []
    assert report.pairs[0].targets == []
    assert report.pairs[0].unaligned == {"A": ["t"], "B": ["t"]}
    assert {"unavailable_target", "no_inference", "metadata_mismatch"} <= {
        i.code for i in report.issues
    }
    empty = compare_passages(panel(graph(), graph()))
    assert not empty.complete and empty.partial and empty.cases == []
    restricted = compare_passages(panel(graph("x"), graph("x"), targets={"A": ["x", "t"]}))
    assert not restricted.complete and len(restricted.cases) == 1
    # A blocked conclusion must not turn into an apparent acceptance match.
    for row in [a, b]:
        row["thesis"] = "x"
        row["claims"]["x"]["proposition"] = "The cluster count is 900."
        row["steps"] = {"s": {"premises": ["y"], "conclusion": "x"}}
    blocked = compare_passages(panel(a, b, targets={"A": ["x"]}))
    assert not blocked.complete and not blocked.cases
    assert any(i.code == "blocked" and i.local_id == "x" for i in blocked.issues)


def test_revision_is_stable_exact_and_insulated_from_edits() -> None:
    a, b = graph("x"), graph("y")
    session = ContrastSession(panel(a, b))
    reference = session.compare()
    assert session.revision == ContrastSession({"readings": {"B": b, "A": a}}).revision
    assert session.revision != ContrastSession(panel(a, b, targets={"A": ["t"]})).revision
    assert session.revision != ContrastSession(panel(a, b, max_cases=2)).revision
    ids = keys(session)
    detached = session.readings
    detached["A"].claims["x"].proposition = "Changed."
    detached["A"].steps.clear()
    session.claims[ids["t"]].ids.clear()
    snapshot = session.compare()
    snapshot.claims[ids["t"]].ids.clear()
    assert session.readings["A"] != detached["A"] and session.compare() == reference
    a["source"]["text"] += " "
    with pytest.raises(ValidationError, match="share the same"):
        panel(a, b)
    b["source"]["text"] += " "
    updated = ContrastSession(panel(a, b))
    assert updated.revision != session.revision and keys(updated)["x"] != ids["x"]
    with pytest.raises(ValueError, match="derived claim"):
        updated.replay(["A"], ids["t"], [ids["x"]])


@pytest.mark.parametrize(
    "options",
    [
        {"targets": {}},
        {"targets": {"A": []}},
        {"targets": {"C": ["t"]}},
        {"targets": {"A": ["u"]}},
        {"targets": {"B": ["t", "t"]}},
        {"max_cases": 0},
        {"max_cases": 10001},
        {"timeout_ms": True},
        {"timeout_ms": 60001},
    ],
)
def test_invalid_scope_or_limits_are_rejected(options: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        panel(graph("x"), graph("y"), **options)


def test_identical_source_and_at_least_two_readers_required() -> None:
    a = graph("x")
    with pytest.raises(ValidationError):
        compare_passages({"readings": {"A": a}})
    with pytest.raises(ValidationError):
        compare_passages({"readings": {str(i): a for i in range(33)}})
    del a["source"]
    with pytest.raises(ValidationError, match="share the same"):
        compare_passages({"readings": {"A": a, "B": a}})
    with pytest.raises(ValueError, match="original source"):
        ContrastSession.single("A", a)


def test_timeout_and_case_limit_never_create_an_agreement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = {"readings": {"A": graph("x"), "B": graph("y"), "C": graph("z")}}
    short = compare_passages({**request, "max_cases": 1})
    assert not short.complete and short.partial and len(short.cases) == 1
    assert len(short.pairs) == 3 and sum(len(p.targets) for p in short.pairs) == 3
    assert short.cases[0].status == "single_withdrawal"

    def timeout(*_: object) -> bool:
        raise BudgetExceeded

    monkeypatch.setattr(Budget, "check", timeout)
    timed = compare_passages(request)
    assert not timed.complete and timed.partial and len(timed.cases) == 1
    assert timed.cases[0].status == "incomplete" and timed.cases[0].witness is None


def test_replay_guards_the_solver_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "holdsup.contrast.PairSearch.primary",
        lambda *_: SearchResult("difference_without_single_withdrawal", []),
    )
    with pytest.raises(RuntimeError, match="did not distinguish"):
        compare_passages(panel(graph("x"), graph("y")))


def _sample(rng: random.Random) -> dict[str, Any]:
    choices = ["x", "y", "z", "m", "xy", "mz", "xzw", "wm", "yz", "xyzw"]
    row = graph(*rng.sample(choices, rng.randint(1, 4)))
    row["steps"]["bridge"] = {
        "premises": [rng.choice("xy")],
        "backing": ["w"],
        "conclusion": "m",
    }
    row["objections"] = {}
    for i in range(rng.randrange(4)):
        kind = rng.choice(["rebut", "undermine", "undercut"])
        by = rng.choice("xyzwmt")
        target = rng.choice(list(row["steps"])) if kind == "undercut" else rng.choice("xyzwmt")
        row["objections"][f"o{i}"] = {
            "by": by,
            "kind": kind,
            "target": target,
            "via": "bridge" if by == "m" else None,
        }
    return row


def test_minimal_withdrawals_and_fallbacks_match_exhaustive_independent_equations() -> None:
    # Four inputs permit all subsets. The independent oracle never calls the
    # production compiler, grounded evaluator, Z3 or the solver's relevance filter.
    rng = random.Random(601)
    inputs = "xyzw"
    states = ["".join(g) for n in range(5) for g in combinations(inputs, n)]
    for _ in range(40):
        request = panel(_sample(rng), _sample(rng), targets={"A": ["t"]}, both_directions=True)
        session = ContrastSession(request)
        case = only(session)
        ids = keys(session)
        observed = {
            grants: [
                reference_frame(arg, FidelityState(grants=list(grants))).labels["t"] == "in"
                for arg in request.readings.values()
            ]
            for grants in states
        }
        joint = [g for g in states if all(observed[g])]
        differs = [g for g in states if sum(observed[g]) == 1]
        wins = [(g, k) for g in joint for k in g if g.replace(k, "") in differs]
        witness = case.witness
        if wins:
            assert case.status == "single_withdrawal"
            first, removed = wins[0]
            assert witness and witness.before and witness.removed == ids[removed]
            assert witness.before.grants == [ids[k] for k in first]
            assert witness.after.grants == [ids[k] for k in first if k != removed]
        elif not joint or differs:
            expected = "difference_without_single_withdrawal" if joint else "no_joint_support"
            assert case.status == expected
            if differs:
                assert witness and witness.before is None and witness.removed is None
                assert witness.after.grants == [ids[k] for k in differs[0]]
            else:
                assert witness is None
        else:
            assert case.status == "no_acceptance_difference"

        if differs:
            assert witness
            granted = "".join(k for k in inputs if ids[k] in witness.after.grants)
            opposite = [g for g in differs if observed[g] != observed[granted]]
        else:
            opposite = []
        if opposite:
            assert case.reverse
            assert case.reverse.before is None and case.reverse.removed is None
            assert case.reverse.after.grants == [ids[k] for k in opposite[0]]
        else:
            assert case.reverse is None


def test_same_groups_can_activate_differently_even_when_acceptance_never_changes() -> None:
    a, b = graph("x", "y"), graph("x", "y")
    b["objections"] = {"answer": {"kind": "undercut", "target": "sx", "by": "y"}}
    session = ContrastSession(panel(a, b))
    case = only(session)
    assert case.status == "no_acceptance_difference" and case.kind == "same_immediate_groups"
    assert case.witness and case.witness.before is None
    after = case.witness.after
    assert after.grants == [keys(session)[k] for k in "xy"]
    assert after.outcomes["A"].steps == ["sx", "sy"]
    assert after.outcomes["B"].steps == ["sy"]
    assert after.outcomes["B"].objections == ["answer"]
    # Duplicate steps with the same inputs are one group for this test.
    b["steps"]["sx2"] = b["steps"]["sx"].copy()
    assert only(ContrastSession(panel(a, b))).witness is None


def test_reverse_distinguishes_an_undercut_from_independent_support() -> None:
    # A budget increase is an objection to the cluster inference in A and
    # an independent reason for investment in B. The first withdrawal tests
    # power contracts, so it cannot expose that distinction on its own.
    a, b = graph("x"), graph("xz", "y")
    a["objections"] = {"budget": {"by": "y", "kind": "undercut", "target": "sx"}}
    legacy = only(ContrastSession(panel(a, b)))
    session = ContrastSession(panel(a, b, both_directions=True))
    ids = keys(session)
    case = only(session)
    assert case.status == "single_withdrawal"
    assert case.witness == legacy.witness and legacy.reverse is None
    assert case.witness and case.witness.before
    assert case.witness.before.grants == [ids["x"], ids["z"]]
    assert case.witness.removed == ids["z"]
    assert case.witness.after.grants == [ids["x"]]
    assert case.witness.after.outcomes["A"].steps == ["sx"]
    assert case.witness.after.outcomes["B"].steps == []
    reverse = case.reverse
    assert reverse and reverse.before is None and reverse.removed is None
    assert reverse.after.grants == [ids["y"]]
    assert reverse.after.outcomes["A"].objections == ["budget"]
    assert reverse.after.outcomes["A"].status == "unsupported"
    assert reverse.after.outcomes["B"].steps == ["sy"]
    assert reverse.after.outcomes["B"].status == "conditional"
    assert reverse.after == session.replay(case.readers, case.target, reverse.after.grants)
    report = session.compare()
    assert ContrastReport.from_json(report.model_dump_json()) == report


def test_reverse_for_fallbacks_with_and_without_joint_support() -> None:
    a, b = graph("x"), graph("y")
    a["objections"] = {"oppose": {"by": "y", "kind": "undercut", "target": "sx"}}
    session = ContrastSession(panel(a, b, both_directions=True))
    ids = keys(session)
    case = only(session)
    assert case.status == "no_joint_support"
    assert case.witness and case.witness.after.grants == [ids["x"]]
    assert case.reverse and case.reverse.after.grants == [ids["y"]]
    # Joint support is possible only under x alone, which has no separating
    # withdrawal. The other assignments can favor either side.
    a, b = graph("x", "y"), graph("x", "z")
    a["objections"] = {
        "o1": {"by": "z", "kind": "undercut", "target": "sx"},
        "o2": {"by": "z", "kind": "undercut", "target": "sy"},
    }
    b["objections"] = {"o": {"by": "y", "kind": "undercut", "target": "sx"}}
    case = only(ContrastSession(panel(a, b, both_directions=True)))
    assert case.status == "difference_without_single_withdrawal"
    assert case.witness and case.witness.after.grants == [ids["y"]]
    assert case.reverse and case.reverse.after.grants == [ids["z"]]


def test_reverse_minimizes_then_uses_source_order_and_keeps_intermediates_derived() -> None:
    a, b = graph("m", "zw"), graph("z")
    a["steps"]["first"] = {"premises": ["x"], "conclusion": "m"}
    a["steps"]["second"] = {"premises": ["y"], "conclusion": "m"}
    session = ContrastSession(panel(a, b, both_directions=True))
    ids = keys(session)
    case = only(session)
    assert case.status == "single_withdrawal"
    assert case.witness and case.witness.after.grants == [ids["z"]]
    assert case.reverse and case.reverse.after.grants == [ids["x"]]
    assert ids["m"] not in case.roots
    assert case.reverse.after.outcomes["A"].steps == ["first", "sm"]
    assert case.reverse.after.outcomes["A"].status == "conditional"
    assert case.reverse.after.outcomes["B"].status == "unsupported"


def test_one_direction_only_and_path_only_have_no_reverse() -> None:
    for a, b in [(graph("xy"), graph("x")), (graph("x"), graph("x", "xy"))]:
        session = ContrastSession(panel(a, b, both_directions=True))
        case = only(session)
        assert case.witness and case.reverse is None
    a, b = graph("x"), graph("y")
    del a["claims"]["y"]
    report = compare_passages(panel(a, b, both_directions=True))
    assert report.complete and report.cases[0].status == "no_joint_support"
    assert report.cases[0].witness and report.cases[0].reverse is None


def test_legacy_revision_and_default_result_are_unchanged() -> None:
    a, b = graph("x"), graph("y")
    old = compare_passages(panel(a, b))
    assert old.revision == "45aa17a6371bd151295460056285b58564b1b4d83952a409ebf56dde9083e30c"
    assert old == compare_passages(panel(a, b, both_directions=False))
    assert old.cases[0].reverse is None
    request = panel(a, b, both_directions=True)
    assert ContrastInput.from_json(request.model_dump_json()) == request
    updated = compare_passages(request)
    assert old.revision != updated.revision and updated.cases[0].reverse
    assert updated.cases[0].model_copy(update={"reverse": None}) == old.cases[0]
    with pytest.raises(ValidationError):
        panel(a, b, both_directions=1)


def test_reverse_timeout_retains_primary_and_marks_comparison_partial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a, b = graph("x"), graph("y")
    primary = compare_passages(panel(a, b))

    def timeout(*_: object, **__: object) -> list[str] | None:
        raise BudgetExceeded

    monkeypatch.setattr(PairSearch, "reverse", timeout)
    report = compare_passages(panel(a, b, both_directions=True))
    assert not report.complete and "Reverse search incomplete" in report.partial[0]
    assert report.cases == primary.cases
    assert report.cases[0].target in report.partial[0]


def test_reverse_replay_rejects_the_original_direction(monkeypatch: pytest.MonkeyPatch) -> None:
    session = ContrastSession(panel(graph("x"), graph("y"), both_directions=True))
    monkeypatch.setattr(PairSearch, "reverse", lambda *args, **kwargs: [keys(session)["y"]])
    with pytest.raises(RuntimeError, match="did not reverse"):
        session.compare()


@pytest.mark.parametrize("layer", ["repair", "external"])
@pytest.mark.parametrize("category", ["claims", "steps", "objections"])
def test_contrast_never_treats_a_separate_layer_as_the_author(
    category: str, layer: str
) -> None:
    proposal = graph("x")
    proposal["objections"] = {"attack": {"by": "m", "kind": "undercut", "target": "sx"}}
    next(iter(proposal[category].values()))["layer"] = layer
    with pytest.raises(ValueError, match="only the author layer"):
        panel(proposal, graph("x"))
    with pytest.raises(ValueError, match="only the author layer"):
        ContrastSession.single("candidate", proposal)
