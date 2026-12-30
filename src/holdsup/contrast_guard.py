"""Retain a baseline unless a reviewed final inference changes with stable acceptance."""

from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import model_validator

from .analysis import Analyzer
from .contrast import ContrastInput, ContrastReport, ContrastSession
from .contrast_review import (
    BlindClaimIndex,
    ContrastDecision,
    ContrastReviewInput,
    _direct_keys,
    resolve_contrasts,
)
from .models import Id, Model

Scope = Literal["same_roots", "shared_roots"]


class PathGuardInput(Model):
    review: ContrastReviewInput
    baseline: Id
    scope: Scope = "same_roots"

    @model_validator(mode="after")
    def check_baseline(self) -> Self:
        if self.baseline not in self.review.plan.readers:
            raise ValueError("the baseline must be one of the reviewed readings")
        return self


class PathGuardResult(Model):
    """A retained baseline can be disputed. Inspect the decision before relying on it."""

    baseline: Id
    scope: Scope
    reading: Id
    changed: bool
    decision: ContrastDecision
    direct_questions: list[Id]
    comparison: ContrastReport | None
    issues: list[str]


def guard_paths(job: PathGuardInput | dict[str, Any]) -> PathGuardResult:
    """Check a candidate on all jointly derived targets, including the shared thesis.

    The guarantee concerns acceptance under common eligible root assignments.
    It does not compare every non-acceptance label or decide what is true.
    """
    data = PathGuardInput.model_validate(job)
    req = data.review
    decision = resolve_contrasts(
        req.request,
        req.plan,
        req.ballots,
        adjudicator=req.adjudicator,
        max_subsets=req.max_subsets,
    )
    result = PathGuardResult(
        baseline=data.baseline,
        scope=data.scope,
        reading=data.baseline,
        changed=False,
        decision=decision,
        direct_questions=[],
        comparison=None,
        issues=[],
    )
    selected = decision.selected
    if selected is None:
        result.issues.append("The review did not select a single graph.")
        return result
    if selected == data.baseline:
        return result

    for key, answer in decision.resolution.answers.items():
        direct = answer.after.direct
        old = req.plan.predictions[key].get(data.baseline)
        new = req.plan.predictions[key].get(selected)
        if (
            direct
            and answer.after.reasons
            and old
            and new
            and old.after == new.after == "yes"
            and old.direct
            and new.direct
            and _direct_keys(old.direct) != _direct_keys(direct) == _direct_keys(new.direct)
        ):
            result.direct_questions.append(key)
    if not result.direct_questions:
        result.issues.append(
            "No reviewed final inference favors the candidate over the baseline."
        )
        return result

    # Recompute on the whole pair. A review may be restricted to a single
    # intermediate target, leaving differences elsewhere in the graph.
    graphs = {k: req.request.readings[k] for k in (data.baseline, selected)}
    pair_session = ContrastSession(
        ContrastInput(
            readings=graphs, timeout_ms=req.request.timeout_ms, max_cases=req.request.max_cases
        )
    )
    report = result.comparison = pair_session.compare()
    pair = report.pairs[0]
    # A change in a detached side argument cannot justify switching the thesis path.
    index = BlindClaimIndex(pair_session)
    paths = {name: Analyzer(g)._ancestors() for name, g in graphs.items()}
    if not any(
        (anchor := index.match(data.baseline, req.plan.packet.questions[key].target))
        and all(index.claims[anchor].ids.get(name) in path for name, path in paths.items())
        for key in result.direct_questions
    ):
        result.issues.append("The reviewed change is outside the reasoning for the thesis.")
    if not report.complete:
        result.issues.append("The full pairwise comparison did not finish.")
    if not any(
        all(report.claims[k].ids[r] == g.thesis for r, g in graphs.items())
        for k in pair.targets
    ):
        result.issues.append("The two readings lack the same aligned, derived thesis.")
    if any(i.code != "reconstructed" for i in report.issues):
        result.issues.append("Some statements or steps cannot be compared reliably.")
    if not pair.roots:
        result.issues.append("There are no shared eligible starting facts.")
    if data.scope == "same_roots" and (
        pair.role_changes or any(len(c.roots) == 1 for c in report.claims.values())
    ):
        result.issues.append("The role or eligibility of a starting fact changed.")
    if any(
        c.status != "no_acceptance_difference"
        and not (c.status == "no_joint_support" and c.witness is None)
        for c in report.cases
    ):
        result.issues.append("Equal acceptance on all shared targets was not established.")
    if not result.issues:
        result.changed = True
        result.reading = selected
    return result
