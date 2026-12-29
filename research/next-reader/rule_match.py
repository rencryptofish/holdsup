"""Detect the same quoted rule used in two different roles, without picking a winner."""

from __future__ import annotations

from holdsup import Argument
from holdsup.models import Id, Model, Text, locate


class RuleDifference(Model):
    """Step and claim IDs are local to their respective graphs."""

    warrant_step: Id
    premise_step: Id
    premise_claim: Id
    quote: Text
    start: int
    end: int


_Span = tuple[int, int]


def _spans(graph: Argument) -> dict[str, _Span]:
    assert graph.source is not None
    result = {}
    for key, claim in graph.claims.items():
        if claim.origin != "stated" or not claim.quote or claim.proposition != claim.quote:
            continue
        positions = locate(graph.source.text, claim.quote, claim.selector)
        if len(positions) == 1:
            result[key] = positions[0]
    return result


def compare_rule_roles(first: Argument, second: Argument) -> list[RuleDifference]:
    """Find a warrant in first used as a required premise in second.

    Require the same stated conclusion and other immediate premises, each
    anchored to the same source occurrence. This is a structural comparison,
    not a judgment about which reading to accept. No graphs are changed.
    """
    first = Argument.model_validate(first)
    second = Argument.model_validate(second)
    if first.source is None or first.source != second.source:
        raise ValueError("supply the same original source for both readings")
    text = first.source.text
    left, right = _spans(first), _spans(second)
    differences = []
    for sid, step in first.steps.items():
        if (
            not step.warrant_quote
            or step.warrant != step.warrant_quote
            or step.backing
            or step.conclusion not in left
            or not left.keys() >= set(step.premises)
        ):
            continue
        positions = locate(text, step.warrant_quote, step.warrant_selector)
        if len(positions) != 1:
            continue
        rule = positions[0]
        expected = {left[k] for k in step.premises} | {rule}
        if len(expected) != len(step.premises) + 1 or left[step.conclusion] in expected:
            continue
        for aid, other in second.steps.items():
            if (
                other.backing
                or other.warrant
                or right.get(other.conclusion) != left[step.conclusion]
                or len(other.premises) != len(expected)
                or {right.get(k) for k in other.premises} != expected
            ):
                continue
            cid = next(k for k in other.premises if right[k] == rule)
            differences.append(
                RuleDifference(
                    warrant_step=sid,
                    premise_step=aid,
                    premise_claim=cid,
                    quote=text[rule[0] : rule[1]],
                    start=rule[0],
                    end=rule[1],
                )
            )
    return differences
