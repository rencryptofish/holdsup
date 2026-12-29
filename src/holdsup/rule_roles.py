"""Find source passages that a reader treats as a rule and another as a premise."""

from __future__ import annotations

from collections import defaultdict

from .models import Argument, Id, Model, Step, Text, locate


class RuleDifference(Model):
    """The first graph supplies the warrant. The second requires it as a claim."""

    warrant_step: Id
    premise_step: Id
    premise_claim: Id
    quote: Text
    start: int
    end: int


_Span = tuple[int, int]


def _anchors(text: str, graph: Argument) -> dict[str, _Span]:
    anchors = {}
    for key, claim in graph.claims.items():
        if claim.origin == "stated" and claim.quote and claim.quote == claim.proposition:
            matches = locate(text, claim.quote, claim.selector)
            if len(matches) == 1:
                anchors[key] = matches[0]
    return anchors


def _inputs(step: Step, spans: dict[str, _Span]) -> dict[_Span, str] | None:
    if step.backing or step.conclusion not in spans:
        return None
    inputs = {spans[k]: k for k in step.premises if k in spans}
    if len(inputs) != len(step.premises) or spans[step.conclusion] in inputs:
        return None
    return inputs


def compare_rule_roles(first: Argument, second: Argument) -> list[RuleDifference]:
    """Find a quoted warrant in first that is a required premise in second.

    Match unique source locations for the rule, immediate conclusion and
    remaining premises. Skip implied inputs, paraphrases and steps with backing.
    Matching source spans does not settle attribution, meaning or which reading
    to use. Neither graph is modified.
    """
    first = Argument.model_validate(first)
    second = Argument.model_validate(second)
    if first.source is None or first.source != second.source:
        raise ValueError("supply the same original source for both readings")
    text = first.source.text
    left, right = _anchors(text, first), _anchors(text, second)
    alternatives: dict[tuple[_Span, frozenset[_Span]], list[tuple[str, dict[_Span, str]]]] = (
        defaultdict(list)
    )
    for aid, other in second.steps.items():
        if other.warrant:
            continue
        inputs = _inputs(other, right)
        if inputs is not None:
            alternatives[right[other.conclusion], frozenset(inputs)].append((aid, inputs))

    differences = []
    for sid, step in first.steps.items():
        if not step.warrant_quote or step.warrant != step.warrant_quote:
            continue
        bases = _inputs(step, left)
        if bases is None:
            continue
        found = locate(text, step.warrant_quote, step.warrant_selector)
        if len(found) != 1 or found[0] in bases:
            continue
        rule = found[0]
        signature = left[step.conclusion], frozenset(bases) | {rule}
        for aid, inputs in alternatives.get(signature, []):
            differences.append(
                RuleDifference(
                    warrant_step=sid,
                    premise_step=aid,
                    premise_claim=inputs[rule],
                    quote=text[rule[0] : rule[1]],
                    start=rule[0],
                    end=rule[1],
                )
            )
    return differences
