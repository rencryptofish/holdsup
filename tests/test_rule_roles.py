"""A shared quotation can license a step or be an independently withdrawable claim."""

import json
from pathlib import Path

import pytest

from holdsup import (
    Analyzer,
    Claim,
    PassagePanel,
    RuleDifference,
    compare_rule_roles,
    review_passages,
)
from holdsup.cli import main
from holdsup.models import Selector

EXAMPLE = Path(__file__).parents[1] / "examples/rule-roles.json"


def readings():
    panel = PassagePanel.from_json(EXAMPLE.read_bytes())
    return panel.readings["principle"], panel.readings["policy"]


def test_same_quote_different_ids_and_different_verdict_under_withdrawal():
    first, second = readings()
    originals = [g.model_dump_json() for g in (first, second)]
    [match] = compare_rule_roles(first, second)
    assert match.warrant_step == "infer" and match.premise_step == "apply"
    assert match.premise_claim == "rule"
    assert match.quote == first.source.text[match.start : match.end]
    assert match.quote == second.claims["rule"].quote
    assert compare_rule_roles(second, first) == []
    assert compare_rule_roles(second, second) == []
    assert [g.model_dump_json() for g in (first, second)] == originals
    assert Analyzer(first).evaluate(assume={"infer", "renewal"}).verdict == "conditional"
    assert Analyzer(second).evaluate(assume={"apply", "paid"}).verdict == "unsupported"
    assert Analyzer(second).evaluate(assume={"apply", "paid", "rule"}).verdict == "conditional"
    assert review_passages({"readings": {"a": first, "b": second}}).selected is None


def test_ambiguous_occurrences_need_compatible_selectors():
    first, second = readings()
    for obj in (first, second):
        obj.source.text += " " + second.claims["rule"].quote
    assert not compare_rule_roles(first, second)
    first.steps["infer"].warrant_selector = Selector(suffix=" Lea renewed.")
    assert not compare_rule_roles(first, second)
    second.claims["rule"].selector = Selector(prefix="extra vote. ")
    assert not compare_rule_roles(first, second)
    second.claims["rule"].selector = first.steps["infer"].warrant_selector
    assert len(compare_rule_roles(first, second)) == 1


def test_mismatched_sources_and_whitespace_offsets():
    first, second = readings()
    first.source.text = "Fête. " + first.source.text.replace("club gives", "club\n  gives")
    with pytest.raises(ValueError, match="same original source"):
        compare_rule_roles(first, second)
    second.source = first.source
    [match] = compare_rule_roles(first, second)
    assert match.quote == first.source.text[match.start : match.end]
    assert match.start == 6 and "\n" in match.quote


def test_skip_implicit_inputs_duplicate_spans_paraphrases_and_backing():
    a, b = readings()
    b.claims["paid"] = Claim(origin="reconstructed", proposition="Lea is a returning member.")
    assert not compare_rule_roles(a, b)
    a, b = readings()
    b.claims["paid"].proposition = "Lea is a returning member."
    assert not compare_rule_roles(a, b)
    a, b = readings()
    b.claims["copy"] = b.claims["paid"]
    b.steps["apply"].premises.append("copy")
    assert not compare_rule_roles(a, b)
    a, b = readings()
    b.steps["apply"].premises.remove("rule")
    b.steps["apply"].backing = ["rule"]
    assert not compare_rule_roles(a, b)
    a, b = readings()
    b.steps["apply"].warrant = "Membership is worth rewarding."
    assert not compare_rule_roles(a, b)


@pytest.mark.parametrize("reverse", [True, False])
def test_review_both_directions_on_cli(tmp_path, capsys, reverse):
    a, b = readings()
    data = {"license": a, "possible_fact": b}
    if reverse:
        data = dict(reversed(data.items()))
    source = tmp_path / "argument.json"
    source.write_text(PassagePanel(readings=data).model_dump_json())
    assert main(["review-passages", str(source), "--rule-roles"]) == 0
    [row] = json.loads(capsys.readouterr().out)
    assert (
        row.pop("warrant_reading") == "license"
        and row.pop("premise_reading") == "possible_fact"
    )
    assert RuleDifference.model_validate(row) == compare_rule_roles(a, b)[0]
